"""Hardcoded glove replacement for hardware-less demos.

Streams a looping, hardcoded EdgeTelemetry sequence directly to the Central
Engine's StreamTelemetry RPC, standing in for the ESP32 firmware + UDP relay +
optical tracker. Position traces a circle in front of the Panda's base so the
EKF's optical update step has a stable, moving target to converge on; IMU
orientation/acceleration are left at rest since only Cartesian position drives
the MoveIt Servo bridge downstream.
"""
import grpc
import time
import math
import sys
import os

sys.path.append(os.path.join(os.path.dirname(__file__), '../ik_solver'))
import telemetry_pb2
import telemetry_pb2_grpc

HZ = 100.0
LOOP_PERIOD_S = 8.0
# Center/orientation match the Panda arm's own well-conditioned "ready" pose
# (panda_link8 in panda_link0 at joint2=-0.785, joint4=-2.356, joint6=1.571,
# joint7=0.785: translation [0.307, 0, 0.59], gripper pointing straight down).
# An identity orientation instead pushes IK toward a wrist singularity that
# Servo can't recover from.
CENTER = (0.307, 0.0, 0.5)  # meters
RADIUS = 0.08  # meters
ORIENTATION = (0.0, 0.924, -0.382, 0.0)  # (w, x, y, z)


def build_packet(t: float) -> "telemetry_pb2.EdgeTelemetry":
    angle = 2 * math.pi * (t % LOOP_PERIOD_S) / LOOP_PERIOD_S

    packet = telemetry_pb2.EdgeTelemetry()
    packet.timestamp_ns = int(t * 1e9)

    imu = packet.imu_array.add()
    imu.sensor_id = "fake_glove"
    imu.orientation.w = ORIENTATION[0]
    imu.orientation.x = ORIENTATION[1]
    imu.orientation.y = ORIENTATION[2]
    imu.orientation.z = ORIENTATION[3]
    imu.linear_acceleration.x = 0.0
    imu.linear_acceleration.y = 0.0
    imu.linear_acceleration.z = 0.0

    packet.optical_tracking_position.x = CENTER[0] + RADIUS * math.cos(angle)
    packet.optical_tracking_position.y = CENTER[1] + RADIUS * math.sin(angle)
    packet.optical_tracking_position.z = CENTER[2]

    packet.flex_sensors.thumb = 0.0
    packet.flex_sensors.index = 0.0

    return packet


def packet_stream():
    start = time.monotonic()
    next_tick = start
    while True:
        yield build_packet(time.monotonic() - start)
        next_tick += 1.0 / HZ
        sleep_for = next_tick - time.monotonic()
        if sleep_for > 0:
            time.sleep(sleep_for)


def main():
    print("[Fake Glove] Connecting to Mime Central Engine at localhost:50051...")
    channel = grpc.insecure_channel('localhost:50051')
    stub = telemetry_pb2_grpc.MimeTelemetryServiceStub(channel)

    print(f"[Fake Glove] Streaming hardcoded circular loop ({LOOP_PERIOD_S}s/rev, "
          f"center={CENTER}, radius={RADIUS}m). No hardware required. Ctrl+C to stop.")
    try:
        response = stub.StreamTelemetry(packet_stream())
        print(f"[Fake Glove] Stream ended. Server response: success={response.success}")
    except grpc.RpcError as e:
        print(f"[Fake Glove] gRPC error: {e.details()}")


if __name__ == '__main__':
    main()
