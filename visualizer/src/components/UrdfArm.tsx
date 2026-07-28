import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import URDFLoader from 'urdf-loader'
import { useJointStates } from '../hooks/useJointStates'

const PANDA_URDF_PATH = '/urdf/panda/panda.urdf'
const PANDA_PACKAGE_MAP = { moveit_resources_panda_description: '/urdf/panda' }

export function UrdfArm() {
  const groupRef = useRef<THREE.Group>(null)
  const [robot, setRobot] = useState<any>(null)
  const { jointAngles } = useJointStates()

  useEffect(() => {
    const manager = new THREE.LoadingManager()
    const loader = new URDFLoader(manager)
    loader.packages = PANDA_PACKAGE_MAP

    loader.load(PANDA_URDF_PATH, (loadedRobot: any) => {
      loadedRobot.traverse((child: any) => {
        if (child.isMesh) {
          child.castShadow = true
          child.receiveShadow = true
          child.material = new THREE.MeshStandardMaterial({
            color: child.material.color || '#64ffda',
            metalness: 0.7,
            roughness: 0.2,
          })
        }
      })
      loadedRobot.rotation.x = -Math.PI / 2 // URDF is Z-up; three.js is Y-up
      setRobot(loadedRobot)
    })
  }, [])

  // Drive each joint directly from live MoveIt Servo output (/joint_states),
  // rather than deriving a single whole-body transform from telemetry.
  useEffect(() => {
    if (!robot || !robot.joints) return
    for (const [name, angle] of Object.entries(jointAngles)) {
      if (robot.joints[name]) {
        robot.joints[name].setJointValue(angle)
      }
    }
  }, [robot, jointAngles])

  return (
    <group ref={groupRef}>
      {robot && <primitive object={robot} />}
    </group>
  )
}
