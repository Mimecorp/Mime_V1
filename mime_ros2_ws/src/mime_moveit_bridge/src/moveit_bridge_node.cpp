#include <memory>
#include <thread>
#include <chrono>

#include <rclcpp/rclcpp.hpp>
#include <geometry_msgs/msg/pose_stamped.hpp>
#include <moveit_msgs/srv/servo_command_type.hpp>

#include <grpcpp/grpcpp.h>
#include "telemetry.grpc.pb.h"

using grpc::Channel;
using grpc::ClientContext;
using grpc::ClientReader;
using grpc::Status;
using mime::telemetry::MimeTelemetryService;
using mime::telemetry::FusedState;
using mime::telemetry::SubscribeRequest;
using moveit_msgs::srv::ServoCommandType;

class MoveItBridgeNode : public rclcpp::Node {
public:
    MoveItBridgeNode(const std::string& node_name, const rclcpp::NodeOptions& options)
        : Node(node_name, options) {

        target_pose_topic_ = this->declare_parameter<std::string>("target_pose_topic", "/servo_node/pose_target_cmds");
        base_frame_ = this->declare_parameter<std::string>("base_frame", "panda_link0");
        target_scale_ = this->declare_parameter<double>("target_scale", 1.0);
        target_offset_x_ = this->declare_parameter<double>("target_offset_x", 0.0);
        target_offset_y_ = this->declare_parameter<double>("target_offset_y", 0.0);
        target_offset_z_ = this->declare_parameter<double>("target_offset_z", 0.0);

        // Topic must match moveit_servo's pose_command_in_topic (servo_params.yaml)
        pose_pub_ = this->create_publisher<geometry_msgs::msg::PoseStamped>(target_pose_topic_, rclcpp::SystemDefaultsQoS());
        switch_command_client_ = this->create_client<ServoCommandType>("/servo_node/switch_command_type");

        // Connect to gRPC Server
        channel_ = grpc::CreateChannel("localhost:50051", grpc::InsecureChannelCredentials());
        stub_ = MimeTelemetryService::NewStub(channel_);

        RCLCPP_INFO(this->get_logger(), "Publishing target poses on '%s' in frame '%s'.",
                    target_pose_topic_.c_str(), base_frame_.c_str());
        RCLCPP_INFO(this->get_logger(), "Connecting to gRPC server at localhost:50051...");
    }

    void start_grpc_thread() {
        grpc_thread_ = std::thread([this]() {
            // Servo starts with no active command type; without this call it silently
            // ignores every pose we publish.
            if (switch_command_client_->wait_for_service(std::chrono::seconds(10))) {
                auto switch_request = std::make_shared<ServoCommandType::Request>();
                switch_request->command_type = ServoCommandType::Request::POSE;
                switch_command_client_->async_send_request(
                    switch_request,
                    [this](rclcpp::Client<ServoCommandType>::SharedFuture future) {
                        RCLCPP_INFO(this->get_logger(), "Servo switch_command_type(POSE) success=%d",
                                    future.get()->success);
                    });
            } else {
                RCLCPP_WARN(this->get_logger(),
                            "/servo_node/switch_command_type not available; Servo may not accept pose commands.");
            }

            SubscribeRequest request;
            ClientContext context;
            
            std::unique_ptr<ClientReader<FusedState>> reader(
                stub_->SubscribeFusedState(&context, request));
            
            FusedState state;
            while (reader->Read(&state)) {
                geometry_msgs::msg::PoseStamped target_pose;
                // MoveIt Servo expects stamped messages with a valid frame_id
                target_pose.header.stamp = this->get_clock()->now();
                target_pose.header.frame_id = base_frame_;

                target_pose.pose.position.x = state.px() * target_scale_ + target_offset_x_;
                target_pose.pose.position.y = state.py() * target_scale_ + target_offset_y_;
                target_pose.pose.position.z = state.pz() * target_scale_ + target_offset_z_;
                
                target_pose.pose.orientation.w = state.orientation().w();
                target_pose.pose.orientation.x = state.orientation().x();
                target_pose.pose.orientation.y = state.orientation().y();
                target_pose.pose.orientation.z = state.orientation().z();
                
                // Publish at high-frequency directly to Servo's PID controller!
                pose_pub_->publish(target_pose);
            }
            Status status = reader->Finish();
            if (!status.ok()) {
                RCLCPP_ERROR(this->get_logger(), "gRPC stream failed: %s", status.error_message().c_str());
            }
        });
    }

    ~MoveItBridgeNode() {
        if (grpc_thread_.joinable()) {
            grpc_thread_.join();
        }
    }

private:
    std::shared_ptr<Channel> channel_;
    std::unique_ptr<MimeTelemetryService::Stub> stub_;
    std::thread grpc_thread_;
    rclcpp::Publisher<geometry_msgs::msg::PoseStamped>::SharedPtr pose_pub_;
    rclcpp::Client<ServoCommandType>::SharedPtr switch_command_client_;

    std::string target_pose_topic_;
    std::string base_frame_;
    double target_scale_;
    double target_offset_x_;
    double target_offset_y_;
    double target_offset_z_;
};

int main(int argc, char** argv) {
    rclcpp::init(argc, argv);
    
    rclcpp::NodeOptions node_options;
    auto node = std::make_shared<MoveItBridgeNode>("moveit_bridge_node", node_options);
    
    node->start_grpc_thread();
    
    rclcpp::spin(node);
    
    rclcpp::shutdown();
    return 0;
}
