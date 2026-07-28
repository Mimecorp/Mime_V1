import { useEffect, useRef, useState } from 'react'

// Minimal rosbridge v2 JSON protocol client for /joint_states.
// No `roslib` dependency needed for a single topic subscription.

const ROSBRIDGE_URL = 'ws://localhost:9090'
const JOINT_STATES_TOPIC = '/joint_states'

export type JointAngles = Record<string, number>

interface JointStateMsg {
  name: string[]
  position: number[]
}

export function useJointStates() {
  const [jointAngles, setJointAngles] = useState<JointAngles>({})
  const [connected, setConnected] = useState(false)
  const socketRef = useRef<WebSocket | null>(null)

  useEffect(() => {
    let cancelled = false
    let reconnectTimer: ReturnType<typeof setTimeout>

    const connect = () => {
      if (cancelled) return
      const socket = new WebSocket(ROSBRIDGE_URL)
      socketRef.current = socket

      socket.onopen = () => {
        setConnected(true)
        socket.send(JSON.stringify({
          op: 'subscribe',
          topic: JOINT_STATES_TOPIC,
          type: 'sensor_msgs/JointState',
        }))
      }

      socket.onmessage = (event) => {
        const data = JSON.parse(event.data)
        if (data.op === 'publish' && data.topic === JOINT_STATES_TOPIC) {
          const msg = data.msg as JointStateMsg
          const angles: JointAngles = {}
          msg.name.forEach((name, i) => {
            angles[name] = msg.position[i]
          })
          setJointAngles(angles)
        }
      }

      socket.onclose = () => {
        setConnected(false)
        if (!cancelled) reconnectTimer = setTimeout(connect, 2000)
      }

      socket.onerror = () => socket.close()
    }

    connect()

    return () => {
      cancelled = true
      clearTimeout(reconnectTimer)
      socketRef.current?.close()
    }
  }, [])

  return { jointAngles, connected }
}
