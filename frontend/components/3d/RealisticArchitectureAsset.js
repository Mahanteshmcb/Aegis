import React, { useMemo } from 'react';
import { Box3, Vector3 } from 'three';
import { useGLTF } from '@react-three/drei';

const FACTORY_URL = '/assets/polyhaven/modular_factory_facade/modular_factory_facade.gltf';

function normalize(scene, dimensions) {
  const clone = scene.clone(true);
  const bounds = new Box3().setFromObject(clone);
  const sourceSize = bounds.getSize(new Vector3());
  if (dimensions) {
    clone.scale.set(
      dimensions[0] / Math.max(sourceSize.x, 0.001),
      dimensions[1] / Math.max(sourceSize.y, 0.001),
      dimensions[2] / Math.max(sourceSize.z, 0.001),
    );
  }
  const scaledBounds = new Box3().setFromObject(clone);
  const center = scaledBounds.getCenter(new Vector3());
  clone.position.set(-center.x, -scaledBounds.min.y, -center.z);
  return clone;
}

export default function RealisticArchitectureAsset({
  position = [0, 0, 0],
  scale = 0.62,
  dimensions,
  onClick,
}) {
  const { scene } = useGLTF(FACTORY_URL);
  const dimensionX = dimensions?.[0];
  const dimensionY = dimensions?.[1];
  const dimensionZ = dimensions?.[2];
  const targetDimensions = useMemo(
    () => (dimensionX === undefined ? null : [dimensionX, dimensionY, dimensionZ]),
    [dimensionX, dimensionY, dimensionZ],
  );
  const model = useMemo(
    () => normalize(scene, targetDimensions),
    [scene, targetDimensions],
  );
  return <primitive object={model} position={position} scale={targetDimensions ? 1 : scale} castShadow receiveShadow onClick={onClick} />;
}

useGLTF.preload(FACTORY_URL);
