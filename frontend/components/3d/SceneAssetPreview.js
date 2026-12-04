import React, { Suspense, useMemo } from 'react';
import { Canvas } from '@react-three/fiber';
import { useGLTF } from '@react-three/drei';
import { Box3, Group, Vector3 } from 'three';

const PREVIEW_ASSET_URLS = {
  'modular-factory-facade': '/assets/polyhaven/modular_factory_facade/modular_factory_facade.gltf',
  'polyhaven-exterior-aircon-unit': '/assets/polyhaven/exterior_aircon_unit/exterior_aircon_unit.gltf',
  'polyhaven-portable-generator': '/assets/polyhaven/portable_generator/portable_generator.gltf',
  'polyhaven-security-camera-01': '/assets/polyhaven/security_camera_01/security_camera_01.gltf',
  'polyhaven-security-camera-02': '/assets/polyhaven/security_camera_02/security_camera_02.gltf',
  'polyhaven-retro-multimeter': '/assets/polyhaven/retro_multimeter/retro_multimeter.gltf',
  'polyhaven-ceiling-fan': '/assets/polyhaven/ceiling_fan/ceiling_fan.gltf',
  'polyhaven-modular-industrial-pipes': '/assets/polyhaven/modular_industrial_pipes_01/modular_industrial_pipes_01.gltf',
  'polyhaven-covered-car': '/assets/polyhaven/covered_car/covered_car.gltf',
  'kenney-oak-tree': '/assets/kenney/nature-kit/Models/GLTF%20format/tree_oak.glb',
  'kenney-pine-tree': '/assets/kenney/nature-kit/Models/GLTF%20format/tree_pineTallA.glb',
  'kenney-large-bush': '/assets/kenney/nature-kit/Models/GLTF%20format/plant_bushLarge.glb',
  'kenney-large-rock': '/assets/kenney/nature-kit/Models/GLTF%20format/rock_largeA.glb',
  'kenney-corn-stage-c': '/assets/kenney/nature-kit/Models/GLTF%20format/crops_cornStageC.glb',
  'kenney-wheat-stage-b': '/assets/kenney/nature-kit/Models/GLTF%20format/crops_wheatStageB.glb',
};

function PreviewModel({ assetId, modelOrientation }) {
  const { scene } = useGLTF(PREVIEW_ASSET_URLS[assetId]);
  const orientationX = (Number.isFinite(Number(modelOrientation?.x)) ? Number(modelOrientation.x) : 0) * (Math.PI / 180);
  const orientationY = (Number.isFinite(Number(modelOrientation?.y)) ? Number(modelOrientation.y) : 0) * (Math.PI / 180);
  const orientationZ = (Number.isFinite(Number(modelOrientation?.z)) ? Number(modelOrientation.z) : 0) * (Math.PI / 180);
  const model = useMemo(() => {
    const root = new Group();
    const orientedModel = new Group();
    const clone = scene.clone(true);
    orientedModel.rotation.set(orientationX, orientationY, orientationZ);
    orientedModel.add(clone);
    root.add(orientedModel);
    root.updateMatrixWorld(true);
    const bounds = new Box3().setFromObject(root);
    const size = bounds.getSize(new Vector3());
    const largestDimension = Math.max(size.x, size.y, size.z, 0.001);
    root.scale.setScalar(1.6 / largestDimension);
    root.updateMatrixWorld(true);
    const scaledBounds = new Box3().setFromObject(root);
    const center = scaledBounds.getCenter(new Vector3());
    root.position.x -= center.x;
    root.position.y -= center.y;
    root.position.z -= center.z;
    root.updateMatrixWorld(true);
    return root;
  }, [scene, orientationX, orientationY, orientationZ]);

  return <primitive object={model} />;
}

class PreviewErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error) {
    console.error(`3D catalog preview ${this.props.assetId} failed to load.`, error);
  }

  render() {
    if (this.state.failed) {
      return <div className="flex h-24 w-32 items-center justify-center rounded bg-slate-900 text-center text-[10px] text-slate-500">3D preview unavailable</div>;
    }
    return this.props.children;
  }
}

export default function SceneAssetPreview({ assetId, assetName, modelOrientation }) {
  if (!PREVIEW_ASSET_URLS[assetId]) {
    return <div role="img" aria-label={`${assetName} 3D preview unavailable`} className="flex h-24 w-32 items-center justify-center rounded bg-slate-900 text-center text-[10px] text-slate-500">No 3D preview</div>;
  }

  return (
    <PreviewErrorBoundary key={assetId} assetId={assetId}>
      <div role="img" aria-label={`${assetName} 3D preview`} className="h-24 w-32 overflow-hidden rounded border border-slate-800 bg-slate-900">
        <Canvas
          camera={{ position: [2.4, 1.8, 2.4], fov: 40, near: 0.1, far: 20 }}
          dpr={1}
          frameloop="demand"
          gl={{ antialias: true, alpha: true, powerPreference: 'low-power' }}
        >
          <ambientLight intensity={1.2} />
          <directionalLight position={[3, 5, 4]} intensity={1.8} />
          <Suspense fallback={<mesh><boxGeometry args={[0.8, 0.8, 0.8]} /><meshStandardMaterial color="#64748b" /></mesh>}>
            <PreviewModel assetId={assetId} modelOrientation={modelOrientation} />
          </Suspense>
        </Canvas>
      </div>
    </PreviewErrorBoundary>
  );
}
