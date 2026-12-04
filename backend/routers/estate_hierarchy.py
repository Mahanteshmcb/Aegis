"""Customer estate hierarchy APIs used by the 3D editor."""
from copy import deepcopy
from datetime import datetime, timedelta
import base64
import binascii
import math
import re
import json
import struct
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import unquote, unquote_to_bytes, urlsplit

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.dependencies import get_current_user, get_db, has_permission
from backend.audit_utils import record_actor_audit_event
from backend.blockchain_connector import get_blockchain_connector
from backend.models.estate_hierarchy import Estate, EstateNode
from backend.models.digital_twin import DigitalTwinDevice

router = APIRouter(prefix="/api/v1/estate-layout", tags=["estate-layout"])
NODE_TYPES = {"zone", "building", "room", "section", "property", "site", "campus", "greenhouse", "warehouse", "office", "facility", "structure", "asset"}
THREE_ACRE_LAYOUT = {
    "width_m": 135.0,
    "depth_m": 90.0,
    "area_m2": 12150.0,
    "area_acres": 3.0023,
    "origin": "site_center",
}

THREE_ACRE_TEMPLATE = [
    ("zone", "Vegetable Garden", None, {"x": -35, "y": 0, "z": -30}, {"x": 40, "y": 0.3, "z": 25}),
    ("zone", "Fruit Orchard", None, {"x": 15, "y": 0, "z": -30}, {"x": 50, "y": 0.3, "z": 20}),
    ("zone", "Research and Workshop", None, {"x": -35, "y": 0, "z": 5}, {"x": 58, "y": 8, "z": 25}),
    ("zone", "Grains and Rice", None, {"x": 28, "y": 0, "z": 5}, {"x": 42, "y": 0.3, "z": 35}),
    ("zone", "Residential Estate", None, {"x": 25, "y": 0, "z": 30}, {"x": 45, "y": 5, "z": 18}),
]
SITE_BLUEPRINTS = {
    "blank": {
        "id": "blank",
        "version": "1.0.0",
        "category": "general",
        "name": "Blank site",
        "description": "An empty site layout ready for customer-defined buildings and zones.",
        "layout": {"width_m": 100.0, "depth_m": 100.0},
        "nodes": [],
    },
    "residential": {
        "id": "residential",
        "version": "1.0.0",
        "category": "residential",
        "name": "Residential property",
        "description": "A starter layout for a home, rooms, and outdoor services.",
        "layout": {"width_m": 40.0, "depth_m": 30.0},
        "nodes": [
            {"node_type": "zone", "name": "Property", "position": {"x": 0, "y": 0, "z": 0}, "dimensions": {"x": 40, "y": 0.3, "z": 30}},
            {"node_type": "building", "name": "Primary Residence", "parent_index": 0, "position": {"x": 0, "y": 0, "z": 1}, "dimensions": {"x": 16, "y": 6, "z": 12}},
            {"node_type": "room", "name": "Living Area", "parent_index": 1, "position": {"x": -4, "y": 1.5, "z": 1}, "dimensions": {"x": 7, "y": 3, "z": 7}},
            {"node_type": "room", "name": "Utility Room", "parent_index": 1, "position": {"x": 4, "y": 1.5, "z": 1}, "dimensions": {"x": 4, "y": 3, "z": 4}},
            {"node_type": "zone", "name": "Outdoor Services", "position": {"x": -12, "y": 0, "z": 8}, "dimensions": {"x": 8, "y": 3, "z": 8}},
        ],
    },
    "farm": {
        "id": "farm",
        "version": "1.0.0",
        "category": "agriculture",
        "name": "Three-acre farm",
        "description": "A planning layout with growing areas, research space, and a residence.",
        "layout": deepcopy(THREE_ACRE_LAYOUT),
        "nodes": [
            *[
                {"node_type": node_type, "name": name, "position": position, "dimensions": dimensions}
                for node_type, name, _, position, dimensions in THREE_ACRE_TEMPLATE
            ],
            {"node_type": "building", "name": "R&D Laboratory and Workshop", "parent_index": 2, "position": {"x": -35, "y": 4, "z": 5}, "dimensions": {"x": 33, "y": 8, "z": 21}},
            {"node_type": "room", "name": "Software Development Lab", "parent_index": 5, "position": {"x": -43, "y": 4, "z": 7}, "dimensions": {"x": 14, "y": 4, "z": 10}},
            {"node_type": "room", "name": "Additive Manufacturing Room", "parent_index": 5, "position": {"x": -28, "y": 4, "z": 7}, "dimensions": {"x": 14, "y": 4, "z": 10}},
            {"node_type": "room", "name": "Server and Control Room", "parent_index": 5, "position": {"x": -35, "y": 4, "z": 15}, "dimensions": {"x": 25, "y": 4, "z": 6}},
        ],
    },
    "industrial": {
        "id": "industrial",
        "version": "1.0.0",
        "category": "industrial",
        "name": "Light industrial facility",
        "description": "A starter layout for production, warehousing, and utility operations.",
        "layout": {"width_m": 200.0, "depth_m": 160.0},
        "nodes": [
            {"node_type": "zone", "name": "Production Site", "position": {"x": 0, "y": 0, "z": 0}, "dimensions": {"x": 200, "y": 0.3, "z": 160}},
            {"node_type": "building", "name": "Manufacturing Hall", "parent_index": 0, "position": {"x": -30, "y": 0, "z": -10}, "dimensions": {"x": 70, "y": 12, "z": 48}},
            {"node_type": "room", "name": "Control Room", "parent_index": 1, "position": {"x": -55, "y": 2, "z": -10}, "dimensions": {"x": 12, "y": 4, "z": 10}},
            {"node_type": "zone", "name": "Warehouse Yard", "position": {"x": 55, "y": 0, "z": -25}, "dimensions": {"x": 55, "y": 0.3, "z": 60}},
            {"node_type": "zone", "name": "Utilities", "position": {"x": 50, "y": 0, "z": 45}, "dimensions": {"x": 35, "y": 0.3, "z": 30}},
        ],
    },
}

REUSABLE_BLUEPRINTS = {
    "building-primary-residence": {
        "id": "building-primary-residence",
        "version": "1.0.0",
        "category": "building",
        "name": "Primary residence",
        "description": "A generic residential building shell.",
        "node_type": "building",
        "dimensions": {"x": 16.0, "y": 6.0, "z": 12.0},
        "model_reference": None,
        "metadata": {"source": "Aegis starter catalog", "capabilities": ["occupancy", "environmental"], "expected_telemetry": ["temperature", "humidity"]},
        "units": "m",
    },
    "building-greenhouse": {
        "id": "building-greenhouse",
        "version": "1.0.0",
        "category": "building",
        "name": "Greenhouse structure",
        "description": "A generic greenhouse structure for growing operations.",
        "node_type": "greenhouse",
        "dimensions": {"x": 24.0, "y": 5.0, "z": 20.0},
        "model_reference": None,
        "metadata": {"source": "Aegis starter catalog", "capabilities": ["climate-control", "irrigation"], "expected_telemetry": ["temperature", "humidity", "soil-moisture"]},
        "units": "m",
    },
    "building-manufacturing-hall": {
        "id": "building-manufacturing-hall",
        "version": "1.0.0",
        "category": "building",
        "name": "Manufacturing hall",
        "description": "A generic light-industrial production structure.",
        "node_type": "building",
        "dimensions": {"x": 70.0, "y": 12.0, "z": 48.0},
        "model_reference": None,
        "metadata": {"source": "Aegis starter catalog", "capabilities": ["production-monitoring"], "expected_telemetry": ["power", "temperature"]},
        "units": "m",
    },
    "zone-growing": {
        "id": "zone-growing",
        "version": "1.0.0",
        "category": "zone",
        "name": "Growing zone",
        "description": "A reusable planted-zone footprint.",
        "node_type": "zone",
        "dimensions": {"x": 30.0, "y": 0.3, "z": 20.0},
        "model_reference": None,
        "metadata": {"source": "Aegis starter catalog", "capabilities": ["irrigation", "soil-monitoring"], "expected_telemetry": ["soil-moisture", "temperature", "humidity"]},
        "units": "m",
    },
    "zone-utilities": {
        "id": "zone-utilities",
        "version": "1.0.0",
        "category": "zone",
        "name": "Utilities zone",
        "description": "A reusable utility and service zone footprint.",
        "node_type": "zone",
        "dimensions": {"x": 35.0, "y": 0.3, "z": 30.0},
        "model_reference": None,
        "metadata": {"source": "Aegis starter catalog", "capabilities": ["power-monitoring", "water-monitoring"], "expected_telemetry": ["power", "flow", "pressure"]},
        "units": "m",
    },
    "asset-soil-sensor": {
        "id": "asset-soil-sensor",
        "version": "1.0.0",
        "category": "asset",
        "name": "Soil sensor",
        "description": "A visual placeholder for a soil-monitoring sensor.",
        "node_type": "asset",
        "dimensions": {"x": 0.1, "y": 0.2, "z": 0.1},
        "model_reference": None,
        "metadata": {"source": "Aegis starter catalog", "capabilities": ["soil-monitoring"], "expected_telemetry": ["soil-moisture", "temperature"], "live_device": False},
        "units": "m",
    },
    "asset-irrigation-valve": {
        "id": "asset-irrigation-valve",
        "version": "1.0.0",
        "category": "asset",
        "name": "Irrigation valve",
        "description": "A visual placeholder for an irrigation actuator.",
        "node_type": "asset",
        "dimensions": {"x": 0.3, "y": 0.4, "z": 0.3},
        "model_reference": None,
        "metadata": {"source": "Aegis starter catalog", "capabilities": ["irrigation-control"], "expected_telemetry": ["flow", "valve-state"], "live_device": False},
        "units": "m",
    },
}

SCENE_ASSET_FORMAT_VERSION = "1.0"
OPERATIONAL_SCENE_ASSET_CATEGORIES = {"equipment", "robot", "sensor", "vehicle"}
SUPPORTED_GLTF_EXTENSIONS = {
    "EXT_materials_bump",
    "EXT_mesh_gpu_instancing",
    "EXT_meshopt_compression",
    "EXT_texture_webp",
    "KHR_lights_punctual",
    "KHR_materials_anisotropy",
    "KHR_materials_clearcoat",
    "KHR_materials_dispersion",
    "KHR_materials_emissive_strength",
    "KHR_materials_iridescence",
    "KHR_materials_ior",
    "KHR_materials_sheen",
    "KHR_materials_specular",
    "KHR_materials_transmission",
    "KHR_materials_unlit",
    "KHR_materials_volume",
    "KHR_mesh_quantization",
    "KHR_texture_transform",
}
SUPPORTED_GLTF_MATERIAL_EXTENSIONS = {
    extension for extension in SUPPORTED_GLTF_EXTENSIONS
    if "materials_" in extension
}


def _kenney_landscape_asset(asset_id: str, name: str, file_name: str, dimensions: dict, description: str) -> dict:
    asset_url = f"/assets/kenney/nature-kit/Models/GLTF%20format/{file_name}.glb"
    return {
        "id": asset_id,
        "version": "1.0.0",
        "name": name,
        "category": "landscape",
        "description": description,
        "format": "glb",
        "url": asset_url,
        "thumbnail": f"/assets/kenney/nature-kit/Isometric/{file_name}_NE.png",
        "dimensions_m": dimensions,
        "scale_policy": "uniform",
        "orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m",
        "source": "Kenney Nature Kit 2.1",
        "source_url": "https://kenney.nl/assets/nature-kit",
        "license": "CC0 1.0 Universal",
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "usage_rights": "CC0; free for personal, educational, and commercial use. Attribution is appreciated but not required.",
        "review_status": "license-reviewed",
        "approved_for_demo": True,
        "lod": {"high": asset_url},
        "max_texture_budget_mb": 0,
        "supported_kinds": [],
    }


def _validate_gltf_resource_uri(
    uri: str,
    model_path: Path,
    public_root: Path,
    expected_size: int | None = None,
) -> int:
    if not isinstance(uri, str) or not uri:
        raise HTTPException(status_code=422, detail="glTF resource URI must be a non-empty string")
    try:
        parsed_uri = urlsplit(uri)
    except ValueError:
        raise HTTPException(status_code=422, detail="glTF resource URI is malformed")
    if parsed_uri.scheme == "data":
        if "," not in uri:
            raise HTTPException(status_code=422, detail="glTF data URI is malformed")
        header, payload = uri.split(",", 1)
        try:
            content = base64.b64decode(payload, validate=True) if header.lower().endswith(";base64") else unquote_to_bytes(payload)
        except (binascii.Error, ValueError):
            raise HTTPException(status_code=422, detail="glTF data URI payload is malformed")
        resource_size = len(content)
    else:
        if (
            parsed_uri.scheme
            or parsed_uri.netloc
            or parsed_uri.query
            or parsed_uri.fragment
            or parsed_uri.path.startswith("/")
            or "\\" in parsed_uri.path
        ):
            raise HTTPException(status_code=422, detail="glTF resources must use local relative paths or valid data URIs")
        resource_path = (model_path.parent / unquote(parsed_uri.path)).resolve()
        try:
            resource_path.relative_to(public_root)
        except ValueError:
            raise HTTPException(status_code=422, detail="glTF resource resolves outside the bundled public asset directory")
        if not resource_path.is_file():
            raise HTTPException(status_code=422, detail="A referenced glTF buffer or texture is missing")
        resource_size = resource_path.stat().st_size
        if resource_size == 0:
            raise HTTPException(status_code=422, detail="A referenced glTF buffer or texture is empty")
    if resource_size > 64 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="A referenced glTF buffer or texture exceeds the 64 MB limit")
    if expected_size is not None and resource_size < expected_size:
        raise HTTPException(status_code=422, detail="A referenced glTF buffer is smaller than its declared byteLength")
    return resource_size


def _is_finite_json_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def _multiply_gltf_matrices(left: list[list[float]], right: list[list[float]]) -> list[list[float]]:
    return [
        [sum(left[row][index] * right[index][column] for index in range(4)) for column in range(4)]
        for row in range(4)
    ]


def _gltf_node_matrix(node: Any) -> list[list[float]]:
    if not isinstance(node, dict):
        raise HTTPException(status_code=422, detail="glTF scene node metadata is malformed")
    if "matrix" in node:
        matrix = node["matrix"]
        if (
            any(field in node for field in ("translation", "rotation", "scale"))
            or not isinstance(matrix, list)
            or len(matrix) != 16
            or any(not _is_finite_json_number(value) for value in matrix)
        ):
            raise HTTPException(status_code=422, detail="glTF scene node matrix is invalid")
        if any(abs(float(matrix[index])) > 1e-8 for index in (3, 7, 11)) or abs(float(matrix[15]) - 1) > 1e-8:
            raise HTTPException(status_code=422, detail="glTF scene node matrix must be affine")
        return [
            [float(matrix[column * 4 + row]) for column in range(4)]
            for row in range(4)
        ]

    translation = node.get("translation", [0, 0, 0])
    rotation = node.get("rotation", [0, 0, 0, 1])
    scale = node.get("scale", [1, 1, 1])
    if (
        not isinstance(translation, list)
        or len(translation) != 3
        or any(not _is_finite_json_number(value) for value in translation)
        or not isinstance(rotation, list)
        or len(rotation) != 4
        or any(not _is_finite_json_number(value) for value in rotation)
        or not isinstance(scale, list)
        or len(scale) != 3
        or any(not _is_finite_json_number(value) for value in scale)
    ):
        raise HTTPException(status_code=422, detail="glTF scene node transform is malformed")

    x, y, z, w = (float(value) for value in rotation)
    quaternion_length = math.sqrt(x * x + y * y + z * z + w * w)
    if not math.isfinite(quaternion_length) or quaternion_length <= 1e-12:
        raise HTTPException(status_code=422, detail="glTF scene node rotation is invalid")
    x, y, z, w = (value / quaternion_length for value in (x, y, z, w))
    rotation_matrix = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    matrix = [[0.0] * 4 for _ in range(4)]
    for row in range(3):
        for column in range(3):
            matrix[row][column] = rotation_matrix[row][column] * float(scale[column])
        matrix[row][3] = float(translation[row])
    matrix[3][3] = 1.0
    return matrix


def _gltf_scene_bounds(document: dict) -> dict[str, list[float]]:
    nodes = document.get("nodes", [])
    meshes = document.get("meshes", [])
    accessors = document.get("accessors", [])
    scenes = document.get("scenes", [])
    if not isinstance(nodes, list) or not nodes:
        raise HTTPException(status_code=422, detail="glTF scene has no nodes")
    if scenes:
        scene_index = document.get("scene", 0)
        if (
            not isinstance(scene_index, int)
            or isinstance(scene_index, bool)
            or scene_index < 0
            or scene_index >= len(scenes)
            or not isinstance(scenes[scene_index], dict)
            or not isinstance(scenes[scene_index].get("nodes", []), list)
        ):
            raise HTTPException(status_code=422, detail="glTF default scene reference is invalid")
        root_nodes = scenes[scene_index].get("nodes", [])
    else:
        child_nodes = set()
        for node in nodes:
            children = node.get("children", []) if isinstance(node, dict) else None
            if not isinstance(children, list):
                raise HTTPException(status_code=422, detail="glTF scene node children are malformed")
            for child in children:
                if (
                    not isinstance(child, int)
                    or isinstance(child, bool)
                    or child < 0
                    or child >= len(nodes)
                ):
                    raise HTTPException(status_code=422, detail="glTF scene child node reference is invalid")
                child_nodes.add(child)
        root_nodes = [index for index in range(len(nodes)) if index not in child_nodes]

    minimum = [math.inf, math.inf, math.inf]
    maximum = [-math.inf, -math.inf, -math.inf]
    visited = set()
    active = set()

    def visit(node_index: Any, parent_matrix: list[list[float]], depth: int) -> None:
        if (
            not isinstance(node_index, int)
            or isinstance(node_index, bool)
            or node_index < 0
            or node_index >= len(nodes)
        ):
            raise HTTPException(status_code=422, detail="glTF scene root or child node reference is invalid")
        if depth > 128:
            raise HTTPException(status_code=422, detail="glTF scene node hierarchy is too deep")
        if node_index in active:
            raise HTTPException(status_code=422, detail="glTF scene node hierarchy contains a cycle")
        if node_index in visited:
            raise HTTPException(status_code=422, detail="glTF scene node is referenced more than once")
        visited.add(node_index)
        active.add(node_index)
        node = nodes[node_index]
        local_matrix = _gltf_node_matrix(node)
        world_matrix = _multiply_gltf_matrices(parent_matrix, local_matrix)
        mesh_index = node.get("mesh")
        if mesh_index is not None:
            if (
                not isinstance(mesh_index, int)
                or isinstance(mesh_index, bool)
                or mesh_index < 0
                or mesh_index >= len(meshes)
            ):
                raise HTTPException(status_code=422, detail="glTF scene node references an invalid mesh")
            for primitive in meshes[mesh_index]["primitives"]:
                position = accessors[primitive["attributes"]["POSITION"]]
                for x in (position["min"][0], position["max"][0]):
                    for y in (position["min"][1], position["max"][1]):
                        for z in (position["min"][2], position["max"][2]):
                            local_point = (x, y, z, 1.0)
                            point = [
                                sum(world_matrix[row][column] * local_point[column] for column in range(4))
                                for row in range(3)
                            ]
                            if any(not math.isfinite(value) for value in point):
                                raise HTTPException(status_code=422, detail="glTF transformed model bounds are not finite")
                            for axis in range(3):
                                minimum[axis] = min(minimum[axis], point[axis])
                                maximum[axis] = max(maximum[axis], point[axis])
        children = node.get("children", [])
        if not isinstance(children, list):
            raise HTTPException(status_code=422, detail="glTF scene node children are malformed")
        for child in children:
            visit(child, world_matrix, depth + 1)
        active.remove(node_index)

    for root_node in root_nodes:
        visit(root_node, [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]], 0)

    if any(not math.isfinite(value) for value in minimum + maximum):
        raise HTTPException(status_code=422, detail="glTF scene contains no rendered mesh geometry")
    return {"min": minimum, "max": maximum}


def _rotate_scene_bounds(bounds: dict[str, list[float]], orientation: Any) -> dict[str, list[float]]:
    if not isinstance(orientation, dict):
        raise HTTPException(status_code=422, detail="Scene asset model orientation is malformed")
    angles = [orientation.get(axis, 0) for axis in ("x", "y", "z")]
    if any(not _is_finite_json_number(angle) for angle in angles):
        raise HTTPException(status_code=422, detail="Scene asset model orientation must contain finite angles")
    x, y, z = (math.radians(float(angle)) for angle in angles)
    cx, sx = math.cos(x), math.sin(x)
    cy, sy = math.cos(y), math.sin(y)
    cz, sz = math.cos(z), math.sin(z)
    rotation = [
        [cy * cz, -cy * sz, sy],
        [cx * sz + sx * sy * cz, cx * cz - sx * sy * sz, -sx * cy],
        [sx * sz - cx * sy * cz, sx * cz + cx * sy * sz, cx * cy],
    ]
    rotated_minimum = [math.inf, math.inf, math.inf]
    rotated_maximum = [-math.inf, -math.inf, -math.inf]
    for x_value in (bounds["min"][0], bounds["max"][0]):
        for y_value in (bounds["min"][1], bounds["max"][1]):
            for z_value in (bounds["min"][2], bounds["max"][2]):
                point = (x_value, y_value, z_value)
                rotated = [
                    sum(rotation[row][axis] * point[axis] for axis in range(3))
                    for row in range(3)
                ]
                for axis in range(3):
                    rotated_minimum[axis] = min(rotated_minimum[axis], rotated[axis])
                    rotated_maximum[axis] = max(rotated_maximum[axis], rotated[axis])
    return {"min": rotated_minimum, "max": rotated_maximum}


def _validate_gltf_document(
    document: Any,
    model_path: Path,
    public_root: Path,
    embedded_bin_length: int | None = None,
) -> None:
    if not isinstance(document, dict) or not isinstance(document.get("asset"), dict):
        raise HTTPException(status_code=422, detail="glTF document or asset metadata is malformed")
    if document["asset"].get("version") != "2.0":
        raise HTTPException(status_code=422, detail="Only GLB/glTF 2.0 is supported")

    buffers = document.get("buffers", [])
    buffer_views = document.get("bufferViews", [])
    images = document.get("images", [])
    accessors = document.get("accessors", [])
    meshes = document.get("meshes", [])
    extensions_used = document.get("extensionsUsed", [])
    extensions_required = document.get("extensionsRequired", [])
    if (
        not isinstance(buffers, list)
        or not isinstance(buffer_views, list)
        or not isinstance(images, list)
        or not isinstance(accessors, list)
        or not isinstance(meshes, list)
    ):
        raise HTTPException(status_code=422, detail="glTF buffers, bufferViews, images, accessors, and meshes must be arrays")
    if (
        not isinstance(extensions_used, list)
        or not isinstance(extensions_required, list)
        or any(not isinstance(extension, str) or not extension for extension in extensions_used + extensions_required)
    ):
        raise HTTPException(status_code=422, detail="glTF extension declarations must be arrays of names")
    if not set(extensions_required).issubset(extensions_used):
        raise HTTPException(status_code=422, detail="glTF required extensions must also appear in extensionsUsed")
    unsupported_required = sorted(set(extensions_required) - SUPPORTED_GLTF_EXTENSIONS)
    if unsupported_required:
        raise HTTPException(
            status_code=422,
            detail=f"glTF requires unsupported renderer extensions: {', '.join(unsupported_required)}",
        )
    unsupported_materials = sorted(
        extension
        for extension in set(extensions_used)
        if ("KHR_materials_" in extension or "EXT_materials_" in extension)
        and extension not in SUPPORTED_GLTF_MATERIAL_EXTENSIONS
    )
    if unsupported_materials:
        raise HTTPException(
            status_code=422,
            detail=f"glTF uses unsupported material extensions: {', '.join(unsupported_materials)}",
        )

    buffer_lengths = []
    for index, buffer in enumerate(buffers):
        if not isinstance(buffer, dict):
            raise HTTPException(status_code=422, detail="glTF buffer metadata is malformed")
        byte_length = buffer.get("byteLength")
        if not isinstance(byte_length, int) or isinstance(byte_length, bool) or byte_length <= 0:
            raise HTTPException(status_code=422, detail="glTF buffers must declare a positive byteLength")
        uri = buffer.get("uri")
        if uri is None:
            if index != 0 or embedded_bin_length is None or byte_length > embedded_bin_length:
                raise HTTPException(status_code=422, detail="glTF buffer URI is missing and no matching GLB binary chunk exists")
        else:
            _validate_gltf_resource_uri(uri, model_path, public_root, byte_length)
        buffer_lengths.append(byte_length)

    for buffer_view in buffer_views:
        if not isinstance(buffer_view, dict):
            raise HTTPException(status_code=422, detail="glTF bufferView metadata is malformed")
        buffer_index = buffer_view.get("buffer")
        byte_offset = buffer_view.get("byteOffset", 0)
        byte_length = buffer_view.get("byteLength")
        if (
            not isinstance(buffer_index, int)
            or isinstance(buffer_index, bool)
            or buffer_index < 0
            or buffer_index >= len(buffer_lengths)
            or not isinstance(byte_offset, int)
            or isinstance(byte_offset, bool)
            or byte_offset < 0
            or not isinstance(byte_length, int)
            or isinstance(byte_length, bool)
            or byte_length <= 0
            or byte_offset + byte_length > buffer_lengths[buffer_index]
        ):
            raise HTTPException(status_code=422, detail="glTF bufferView references invalid buffer bounds")

    for image in images:
        if not isinstance(image, dict):
            raise HTTPException(status_code=422, detail="glTF image metadata is malformed")
        uri = image.get("uri")
        buffer_view_index = image.get("bufferView")
        if uri is not None and buffer_view_index is not None:
            raise HTTPException(status_code=422, detail="glTF images cannot specify both uri and bufferView")
        if uri is not None:
            _validate_gltf_resource_uri(uri, model_path, public_root)
        elif (
            not isinstance(buffer_view_index, int)
            or isinstance(buffer_view_index, bool)
            or buffer_view_index < 0
            or buffer_view_index >= len(buffer_views)
            or not isinstance(image.get("mimeType"), str)
        ):
            raise HTTPException(status_code=422, detail="glTF image must reference a local URI or a valid bufferView")

    for mesh in meshes:
        if not isinstance(mesh, dict) or not isinstance(mesh.get("primitives"), list) or not mesh["primitives"]:
            raise HTTPException(status_code=422, detail="glTF mesh primitives are malformed")
        for primitive in mesh["primitives"]:
            attributes = primitive.get("attributes") if isinstance(primitive, dict) else None
            position_index = attributes.get("POSITION") if isinstance(attributes, dict) else None
            if (
                not isinstance(position_index, int)
                or isinstance(position_index, bool)
                or position_index < 0
                or position_index >= len(accessors)
            ):
                raise HTTPException(status_code=422, detail="glTF mesh POSITION attribute must reference a valid accessor")
            position = accessors[position_index]
            if not isinstance(position, dict) or position.get("type") != "VEC3":
                raise HTTPException(status_code=422, detail="glTF POSITION accessor must contain three-dimensional vectors")
            count = position.get("count")
            component_type = position.get("componentType")
            if (
                not isinstance(count, int)
                or isinstance(count, bool)
                or count <= 0
                or not isinstance(component_type, int)
                or isinstance(component_type, bool)
                or component_type not in {5120, 5121, 5122, 5123, 5125, 5126}
            ):
                raise HTTPException(status_code=422, detail="glTF POSITION accessor count or component type is invalid")
            component_size = {
                5120: 1,
                5121: 1,
                5122: 2,
                5123: 2,
                5125: 4,
                5126: 4,
            }[component_type]
            element_size = component_size * 3
            accessor_byte_offset = position.get("byteOffset", 0)
            if (
                not isinstance(accessor_byte_offset, int)
                or isinstance(accessor_byte_offset, bool)
                or accessor_byte_offset < 0
                or accessor_byte_offset % component_size != 0
            ):
                raise HTTPException(status_code=422, detail="glTF POSITION accessor byteOffset is invalid")
            buffer_view_index = position.get("bufferView")
            if buffer_view_index is not None and (
                not isinstance(buffer_view_index, int)
                or isinstance(buffer_view_index, bool)
                or buffer_view_index < 0
                or buffer_view_index >= len(buffer_views)
            ):
                raise HTTPException(status_code=422, detail="glTF POSITION accessor references an invalid bufferView")
            sparse = position.get("sparse")
            if buffer_view_index is None and not isinstance(sparse, dict):
                raise HTTPException(status_code=422, detail="glTF POSITION accessor has no vertex data")
            if buffer_view_index is not None:
                position_buffer_view = buffer_views[buffer_view_index]
                stride = position_buffer_view.get("byteStride", element_size)
                if (
                    not isinstance(stride, int)
                    or isinstance(stride, bool)
                    or stride < element_size
                    or stride > 252
                    or stride % 4 != 0
                    or accessor_byte_offset + ((count - 1) * stride) + element_size
                    > position_buffer_view["byteLength"]
                ):
                    raise HTTPException(status_code=422, detail="glTF POSITION accessor exceeds its bufferView bounds")
            if sparse is not None:
                sparse_count = sparse.get("count") if isinstance(sparse, dict) else None
                sparse_indices = sparse.get("indices") if isinstance(sparse, dict) else None
                sparse_values = sparse.get("values") if isinstance(sparse, dict) else None
                index_component_sizes = {5121: 1, 5123: 2, 5125: 4}
                if (
                    not isinstance(sparse_count, int)
                    or isinstance(sparse_count, bool)
                    or sparse_count <= 0
                    or sparse_count > count
                    or not isinstance(sparse_indices, dict)
                    or not isinstance(sparse_values, dict)
                ):
                    raise HTTPException(status_code=422, detail="glTF sparse POSITION accessor metadata is malformed")
                index_view_index = sparse_indices.get("bufferView")
                index_component_type = sparse_indices.get("componentType")
                index_byte_offset = sparse_indices.get("byteOffset", 0)
                values_view_index = sparse_values.get("bufferView")
                values_byte_offset = sparse_values.get("byteOffset", 0)
                if (
                    not isinstance(index_view_index, int)
                    or isinstance(index_view_index, bool)
                    or index_view_index < 0
                    or index_view_index >= len(buffer_views)
                    or not isinstance(values_view_index, int)
                    or isinstance(values_view_index, bool)
                    or values_view_index < 0
                    or values_view_index >= len(buffer_views)
                    or not isinstance(index_component_type, int)
                    or isinstance(index_component_type, bool)
                    or index_component_type not in index_component_sizes
                    or not isinstance(index_byte_offset, int)
                    or isinstance(index_byte_offset, bool)
                    or index_byte_offset < 0
                    or index_byte_offset % index_component_sizes[index_component_type] != 0
                    or not isinstance(values_byte_offset, int)
                    or isinstance(values_byte_offset, bool)
                    or values_byte_offset < 0
                    or values_byte_offset % component_size != 0
                    or index_byte_offset + (sparse_count * index_component_sizes[index_component_type])
                    > buffer_views[index_view_index]["byteLength"]
                    or values_byte_offset + (sparse_count * element_size)
                    > buffer_views[values_view_index]["byteLength"]
                ):
                    raise HTTPException(status_code=422, detail="glTF sparse POSITION accessor exceeds its bufferView bounds")
            bounds = [position.get("min"), position.get("max")]
            if any(
                not isinstance(bound, list)
                or len(bound) != 3
                or any(not _is_finite_json_number(component) for component in bound)
                for bound in bounds
            ):
                raise HTTPException(status_code=422, detail="glTF POSITION accessor must declare finite 3D bounds")
            if any(position["max"][axis] < position["min"][axis] for axis in range(3)):
                raise HTTPException(status_code=422, detail="glTF POSITION accessor bounds are inverted")
            if not any(position["max"][axis] > position["min"][axis] for axis in range(3)):
                raise HTTPException(status_code=422, detail="glTF POSITION accessor bounds have no spatial extent")


def _validate_scene_model(
    model_path: Path,
    public_root: Path,
) -> tuple[str, dict[str, list[float]]]:
    suffix = model_path.suffix.lower()
    try:
        content = model_path.read_bytes()
    except OSError:
        raise HTTPException(status_code=422, detail="Scene asset file could not be read")
    if len(content) <= 12:
        raise HTTPException(status_code=422, detail="Scene asset file is too small or malformed")
    if len(content) > 64 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="Scene asset exceeds the 64 MB model size limit")

    if suffix == ".glb":
        magic, version, declared_length = struct.unpack_from("<4sII", content)
        if magic != b"glTF":
            raise HTTPException(status_code=422, detail="GLB magic header is invalid")
        if version != 2:
            raise HTTPException(status_code=422, detail="Only GLB/glTF 2.0 is supported")
        if declared_length != len(content):
            raise HTTPException(status_code=422, detail="GLB declared length does not match file size")

        document = None
        embedded_bin_length = None
        offset = 12
        while offset < len(content):
            if len(content) - offset < 8:
                raise HTTPException(status_code=422, detail="GLB chunk header is truncated")
            chunk_length, chunk_type = struct.unpack_from("<I4s", content, offset)
            chunk_start = offset + 8
            chunk_end = chunk_start + chunk_length
            if chunk_length % 4 or chunk_end > len(content):
                raise HTTPException(status_code=422, detail="GLB chunk length or alignment is invalid")
            chunk = content[chunk_start:chunk_end]
            if offset == 12 and chunk_type != b"JSON":
                raise HTTPException(status_code=422, detail="GLB JSON chunk must be first")
            if chunk_type == b"JSON":
                if document is not None:
                    raise HTTPException(status_code=422, detail="GLB contains multiple JSON chunks")
                try:
                    document = json.loads(chunk.rstrip(b" \t\r\n\0").decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
                    raise HTTPException(status_code=422, detail="GLB JSON chunk is malformed")
            elif chunk_type == b"BIN\0":
                if embedded_bin_length is not None:
                    raise HTTPException(status_code=422, detail="GLB contains multiple binary chunks")
                embedded_bin_length = chunk_length
            offset = chunk_end
        if document is None:
            raise HTTPException(status_code=422, detail="GLB JSON chunk is missing")
        _validate_gltf_document(document, model_path, public_root, embedded_bin_length)
        bounds = _gltf_scene_bounds(document)
    elif suffix == ".gltf":
        try:
            document = json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            raise HTTPException(status_code=422, detail="glTF JSON is malformed")
        _validate_gltf_document(document, model_path, public_root)
        bounds = _gltf_scene_bounds(document)
    else:
        raise HTTPException(status_code=422, detail="Scene asset format must be GLB or glTF")
    return suffix.lstrip("."), bounds


SCENE_ASSETS = {
    "utility-vehicle": {
        "id": "utility-vehicle", "version": "1.0.0", "name": "Toy utility vehicle",
        "category": "vehicle", "description": "Generic bundled vehicle placeholder; not an exact estate vehicle.",
        "format": "glb", "url": "/models/ToyCar.glb", "thumbnail": None,
        "dimensions_m": {"x": 1.8, "y": 1.0, "z": 3.8}, "orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m", "source": "Khronos glTF Sample Assets · ToyCar",
        "source_url": "https://github.com/KhronosGroup/glTF-Sample-Assets/blob/main/Models/ToyCar/README.md",
        "license": "CC0 1.0 Universal",
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "usage_rights": "CC0; no attribution required. Retain source and license metadata with redistributed copies.",
        "review_status": "license-reviewed", "approved_for_demo": True,
        "lod": {"high": "/models/ToyCar.glb"}, "max_texture_budget_mb": 16, "supported_kinds": ["robot"],
    },
    "service-truck": {
        "id": "service-truck", "version": "1.0.0", "name": "Service vehicle",
        "category": "vehicle", "description": "Generic CC0 covered-car model used as an illustrative service vehicle; not a truck or exact estate vehicle.",
        "format": "gltf", "url": "/assets/polyhaven/covered_car/covered_car.gltf", "thumbnail": "/assets/polyhaven/covered_car/covered_car_thumbnail.webp",
        "dimensions_m": {"x": 1.789, "y": 1.411, "z": 4.38}, "orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m", "source": "Poly Haven · Covered Car",
        "source_url": "https://polyhaven.com/a/covered_car",
        "license": "CC0 1.0 Universal", "license_url": "https://polyhaven.com/license",
        "usage_rights": "CC0; attribution appreciated but not required. Retain the source and license record with redistributed copies.",
        "review_status": "license-reviewed", "approved_for_demo": True,
        "lod": {"high": "/assets/polyhaven/covered_car/covered_car.gltf"}, "max_texture_budget_mb": 4, "supported_kinds": ["robot"],
    },
    "equipment-crate": {
        "id": "equipment-crate", "version": "1.0.0", "name": "Equipment crate",
        "category": "equipment", "description": "Generic bundled crate placeholder for an actuator or equipment node.",
        "format": "procedural", "url": None, "thumbnail": None,
        "dimensions_m": {"x": 1.0, "y": 1.0, "z": 1.0}, "orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m", "source": "Aegis project-owned procedural geometry",
        "license": "Aegis project-owned", "usage_rights": "Project-owned software geometry; no external model asset.",
        "review_status": "approved-fallback", "approved_for_demo": True,
        "lod": {"high": None}, "max_texture_budget_mb": 0, "supported_kinds": ["actuator"],
    },
    "fox-robot": {
        "id": "fox-robot", "version": "1.0.0", "name": "Procedural robot",
        "category": "robot", "description": "Aegis procedural robot placeholder; not a real robot or physical asset.",
        "format": "procedural", "url": None, "thumbnail": None,
        "dimensions_m": {"x": 1.2, "y": 0.8, "z": 1.6}, "orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m", "source": "Aegis project-owned procedural geometry",
        "license": "Aegis project-owned", "usage_rights": "Project-owned software geometry; no external model asset.",
        "review_status": "approved-fallback", "approved_for_demo": True,
        "lod": {"high": None}, "max_texture_budget_mb": 0, "supported_kinds": ["robot"],
    },
    "sensor-placeholder": {
        "id": "sensor-placeholder", "version": "1.0.0", "name": "Sensor placeholder",
        "category": "sensor", "description": "Procedural sensor representation; no bundled GLB is implied.",
        "format": "procedural", "url": None, "thumbnail": None,
        "dimensions_m": {"x": 0.1, "y": 0.2, "z": 0.1}, "orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m", "source": "Aegis procedural fallback",
        "license": "Aegis project-owned procedural geometry", "usage_rights": "Approved software fallback",
        "review_status": "approved-fallback", "approved_for_demo": True,
        "lod": {"high": None}, "max_texture_budget_mb": 0, "supported_kinds": ["sensor"],
    },
    "modular-factory-facade": {
        "id": "modular-factory-facade", "version": "1.0.0", "name": "Modular factory facade",
        "category": "building",
        "description": "Detailed modular industrial facade; architectural visual asset, not a surveyed or complete building model.",
        "format": "gltf",
        "url": "/assets/polyhaven/modular_factory_facade/modular_factory_facade.gltf",
        "thumbnail": "/assets/polyhaven/modular_factory_facade/modular_factory_facade_thumbnail.webp",
        "dimensions_m": {"x": 53.33, "y": 29.0, "z": 5.356},
        "scale_policy": "uniform",
        "orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m",
        "source": "Poly Haven · modular_factory_facade · James Ray Cock",
        "source_url": "https://polyhaven.com/a/modular_factory_facade",
        "license": "CC0 1.0 Universal",
        "license_url": "https://polyhaven.com/license",
        "usage_rights": "CC0; attribution appreciated but not required. Retain this source and license record with redistributed copies.",
        "review_status": "license-reviewed",
        "approved_for_demo": True,
        "lod": {"high": "/assets/polyhaven/modular_factory_facade/modular_factory_facade.gltf"},
        "max_texture_budget_mb": 16,
        "supported_kinds": [],
    },
    "polyhaven-exterior-aircon-unit": {
        "id": "polyhaven-exterior-aircon-unit", "version": "1.0.0",
        "name": "Exterior HVAC unit variants", "category": "equipment",
        "description": "Two clean/weathered condenser-unit variants; illustrative equipment, not a specific installed unit.",
        "format": "gltf",
        "url": "/assets/polyhaven/exterior_aircon_unit/exterior_aircon_unit.gltf",
        "thumbnail": "/assets/polyhaven/exterior_aircon_unit/exterior_aircon_unit_thumbnail.webp",
        "dimensions_m": {"x": 1.8, "y": 0.928, "z": 0.374},
        "scale_policy": "uniform",
        "orientation": {"x": 0, "y": 0, "z": 0},
        "model_orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m",
        "source": "Poly Haven · Exterior Aircon Unit · Monsta3D",
        "source_url": "https://polyhaven.com/a/exterior_aircon_unit",
        "license": "CC0 1.0 Universal",
        "license_url": "https://polyhaven.com/license",
        "usage_rights": "CC0; attribution appreciated but not required. Retain the source and license record with redistributed copies.",
        "review_status": "license-reviewed", "approved_for_demo": True,
        "lod": {"high": "/assets/polyhaven/exterior_aircon_unit/exterior_aircon_unit.gltf"},
        "max_texture_budget_mb": 16, "supported_kinds": ["actuator"],
    },
    "polyhaven-portable-generator": {
        "id": "polyhaven-portable-generator", "version": "1.0.0",
        "name": "Portable generator", "category": "equipment",
        "description": "Detailed generic portable generator; illustrative backup-power equipment, not a specific installed unit.",
        "format": "gltf",
        "url": "/assets/polyhaven/portable_generator/portable_generator.gltf",
        "thumbnail": "/assets/polyhaven/portable_generator/portable_generator_thumbnail.webp",
        "dimensions_m": {"x": 0.818, "y": 0.577, "z": 0.564},
        "scale_policy": "uniform",
        "orientation": {"x": 0, "y": 0, "z": 0},
        "model_orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m",
        "source": "Poly Haven · Portable Generator · James Ray Cock",
        "source_url": "https://polyhaven.com/a/portable_generator",
        "license": "CC0 1.0 Universal",
        "license_url": "https://polyhaven.com/license",
        "usage_rights": "CC0; attribution appreciated but not required. Retain the source and license record with redistributed copies.",
        "review_status": "license-reviewed", "approved_for_demo": True,
        "lod": {"high": "/assets/polyhaven/portable_generator/portable_generator.gltf"},
        "max_texture_budget_mb": 8, "supported_kinds": ["actuator"],
    },
    "polyhaven-security-camera-01": {
        "id": "polyhaven-security-camera-01", "version": "1.0.0",
        "name": "Security camera 01", "category": "sensor",
        "description": "Wall-mounted CCTV camera model for visual planning; no live camera feed or sensor state is implied.",
        "format": "gltf",
        "url": "/assets/polyhaven/security_camera_01/security_camera_01.gltf",
        "thumbnail": "/assets/polyhaven/security_camera_01/security_camera_01_thumbnail.webp",
        "dimensions_m": {"x": 0.17, "y": 0.554, "z": 0.286},
        "scale_policy": "uniform",
        "orientation": {"x": 0, "y": 0, "z": 0},
        "model_orientation": {"x": -90, "y": 0, "z": 0},
        "scale_unit": "m",
        "source": "Poly Haven · Security Camera 01 · Alexander Otterbeck and Yann Kervran",
        "source_url": "https://polyhaven.com/a/security_camera_01",
        "license": "CC0 1.0 Universal",
        "license_url": "https://polyhaven.com/license",
        "usage_rights": "CC0; attribution appreciated but not required. Retain the source and license record with redistributed copies.",
        "review_status": "license-reviewed", "approved_for_demo": True,
        "lod": {"high": "/assets/polyhaven/security_camera_01/security_camera_01.gltf"},
        "max_texture_budget_mb": 8, "supported_kinds": ["sensor"],
    },
    "polyhaven-security-camera-02": {
        "id": "polyhaven-security-camera-02", "version": "1.0.0",
        "name": "Security camera 02", "category": "sensor",
        "description": "Rigged-style CCTV housing and bracket for visual planning; no live camera feed or motion detection is implied.",
        "format": "gltf",
        "url": "/assets/polyhaven/security_camera_02/security_camera_02.gltf",
        "thumbnail": "/assets/polyhaven/security_camera_02/security_camera_02_thumbnail.png",
        "dimensions_m": {"x": 0.140666, "y": 0.208589, "z": 0.393785},
        "scale_policy": "uniform",
        "orientation": {"x": 0, "y": 0, "z": 0},
        "model_orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m",
        "source": "Poly Haven · Security Camera 02",
        "source_url": "https://polyhaven.com/a/security_camera_02",
        "license": "CC0 1.0 Universal",
        "license_url": "https://polyhaven.com/license",
        "usage_rights": "CC0; attribution appreciated but not required. Retain the source and license record with redistributed copies.",
        "review_status": "license-reviewed", "approved_for_demo": True,
        "lod": {"high": "/assets/polyhaven/security_camera_02/security_camera_02.gltf"},
        "max_texture_budget_mb": 4, "supported_kinds": ["sensor"],
    },
    "polyhaven-retro-multimeter": {
        "id": "polyhaven-retro-multimeter", "version": "1.0.0",
        "name": "Retro multimeter", "category": "sensor",
        "description": "Analog electrical meter for energy-monitoring visualization; readings remain software-simulated.",
        "format": "gltf",
        "url": "/assets/polyhaven/retro_multimeter/retro_multimeter.gltf",
        "thumbnail": "/assets/polyhaven/retro_multimeter/retro_multimeter_thumbnail.png",
        "dimensions_m": {"x": 0.215974, "y": 0.278638, "z": 0.202642},
        "scale_policy": "uniform",
        "orientation": {"x": 0, "y": 0, "z": 0},
        "model_orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m",
        "source": "Poly Haven · Retro Multimeter",
        "source_url": "https://polyhaven.com/a/retro_multimeter",
        "license": "CC0 1.0 Universal",
        "license_url": "https://polyhaven.com/license",
        "usage_rights": "CC0; attribution appreciated but not required. Retain the source and license record with redistributed copies.",
        "review_status": "license-reviewed", "approved_for_demo": True,
        "lod": {"high": "/assets/polyhaven/retro_multimeter/retro_multimeter.gltf"},
        "max_texture_budget_mb": 4, "supported_kinds": ["sensor"],
    },
    "polyhaven-ceiling-fan": {
        "id": "polyhaven-ceiling-fan", "version": "1.0.0",
        "name": "Ceiling fan", "category": "equipment",
        "description": "Ceiling-mounted ventilation model for planning; no physical fan control is implied.",
        "format": "gltf",
        "url": "/assets/polyhaven/ceiling_fan/ceiling_fan.gltf",
        "thumbnail": "/assets/polyhaven/ceiling_fan/ceiling_fan_thumbnail.png",
        "dimensions_m": {"x": 1.46, "y": 0.52, "z": 1.46},
        "scale_policy": "uniform",
        "orientation": {"x": 0, "y": 0, "z": 0},
        "model_orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m",
        "source": "Poly Haven · Ceiling Fan",
        "source_url": "https://polyhaven.com/a/ceiling_fan",
        "license": "CC0 1.0 Universal",
        "license_url": "https://polyhaven.com/license",
        "usage_rights": "CC0; attribution appreciated but not required. Retain the source and license record with redistributed copies.",
        "review_status": "license-reviewed", "approved_for_demo": True,
        "lod": {"high": "/assets/polyhaven/ceiling_fan/ceiling_fan.gltf"},
        "max_texture_budget_mb": 4, "supported_kinds": ["actuator"],
    },
    "polyhaven-modular-industrial-pipes": {
        "id": "polyhaven-modular-industrial-pipes", "version": "1.0.0",
        "name": "Industrial pipe and valve assembly", "category": "equipment",
        "description": "Modular pipework and valve parts for utility planning; not an installed or connected water system.",
        "format": "gltf",
        "url": "/assets/polyhaven/modular_industrial_pipes_01/modular_industrial_pipes_01.gltf",
        "thumbnail": "/assets/polyhaven/modular_industrial_pipes_01/modular_industrial_pipes_01_thumbnail.png",
        "dimensions_m": {"x": 1.402802, "y": 1.95464, "z": 0.307596},
        "scale_policy": "uniform",
        "orientation": {"x": 0, "y": 0, "z": 0},
        "model_orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m",
        "source": "Poly Haven · Modular Industrial Pipes 01",
        "source_url": "https://polyhaven.com/a/modular_industrial_pipes_01",
        "license": "CC0 1.0 Universal",
        "license_url": "https://polyhaven.com/license",
        "usage_rights": "CC0; attribution appreciated but not required. Retain the source and license record with redistributed copies.",
        "review_status": "license-reviewed", "approved_for_demo": True,
        "lod": {"high": "/assets/polyhaven/modular_industrial_pipes_01/modular_industrial_pipes_01.gltf"},
        "max_texture_budget_mb": 8, "supported_kinds": ["actuator"],
    },
    "polyhaven-covered-car": {
        "id": "polyhaven-covered-car", "version": "1.0.0",
        "name": "Covered car", "category": "vehicle",
        "description": "CC0 covered-car model for vehicle visualization; illustrative, not a specific fleet vehicle.",
        "format": "gltf",
        "url": "/assets/polyhaven/covered_car/covered_car.gltf",
        "thumbnail": "/assets/polyhaven/covered_car/covered_car_thumbnail.webp",
        "dimensions_m": {"x": 1.789, "y": 1.411, "z": 4.38},
        "scale_policy": "uniform",
        "orientation": {"x": 0, "y": 0, "z": 0},
        "model_orientation": {"x": 0, "y": 0, "z": 0},
        "scale_unit": "m",
        "source": "Poly Haven · Covered Car",
        "source_url": "https://polyhaven.com/a/covered_car",
        "license": "CC0 1.0 Universal",
        "license_url": "https://polyhaven.com/license",
        "usage_rights": "CC0; attribution appreciated but not required. Retain the source and license record with redistributed copies.",
        "review_status": "license-reviewed", "approved_for_demo": True,
        "lod": {"high": "/assets/polyhaven/covered_car/covered_car.gltf"},
        "max_texture_budget_mb": 4, "supported_kinds": ["robot"],
    },
    "kenney-oak-tree": _kenney_landscape_asset(
        "kenney-oak-tree", "Oak tree", "tree_oak",
        {"x": 3.66, "y": 7.0, "z": 4.22},
        "Stylized reusable landscape tree; not an exact surveyed or species-verified tree.",
    ),
    "kenney-pine-tree": _kenney_landscape_asset(
        "kenney-pine-tree", "Tall pine tree", "tree_pineTallA",
        {"x": 2.02, "y": 8.0, "z": 2.05},
        "Stylized reusable pine tree; not an exact surveyed or species-verified tree.",
    ),
    "kenney-large-bush": _kenney_landscape_asset(
        "kenney-large-bush", "Large bush", "plant_bushLarge",
        {"x": 2.31, "y": 1.5, "z": 2.07},
        "Stylized reusable bush; not a surveyed or species-verified plant.",
    ),
    "kenney-large-rock": _kenney_landscape_asset(
        "kenney-large-rock", "Large landscape rock", "rock_largeA",
        {"x": 3.63, "y": 1.2, "z": 4.69},
        "Stylized reusable landscape rock; not a surveyed terrain feature.",
    ),
    "kenney-corn-stage-c": _kenney_landscape_asset(
        "kenney-corn-stage-c", "Corn plant (stage C)", "crops_cornStageC",
        {"x": 0.304, "y": 1.25, "z": 0.304},
        "Stylized illustrative corn plant mesh at kit stage C; not cultivar-accurate or field-surveyed.",
    ),
    "kenney-wheat-stage-b": _kenney_landscape_asset(
        "kenney-wheat-stage-b", "Wheat crop (stage B)", "crops_wheatStageB",
        {"x": 0.54, "y": 0.535, "z": 0.447},
        "Stylized illustrative wheat mesh at kit stage B; not cultivar-accurate or field-surveyed.",
    ),
}


DEMONSTRATION_SCENE_CONTRACT = {
    "version": "1.0.0",
    "estate": {
        "name": "Aegis software-first demonstration estate",
        "layout": "Three-acre starter estate",
        "mode": "simulation-only",
    },
    "camera_views": [
        {"id": "geographic", "name": "Geographic overview", "purpose": "map and site-local context"},
        {"id": "estate-overview", "name": "Estate overview", "purpose": "whole-site context"},
        {"id": "building-exterior", "name": "Building exterior", "purpose": "sample or reviewed structure context"},
        {"id": "asset-inspector", "name": "Asset inspector", "purpose": "selected model, provenance, and twin status"},
        {"id": "operations-yard", "name": "Operations yard", "purpose": "critical operational assets"},
        {"id": "growing-areas", "name": "Growing areas", "purpose": "greenhouse and agricultural zones"},
        {"id": "facility-inspector", "name": "Facility inspector", "purpose": "hierarchy, provenance, and twin status"},
    ],
    "critical_assets": [
        {"id": "growth-zones", "name": "Growing zones", "source": "tenant estate hierarchy", "evidence": "inferred planning geometry"},
        {"id": "greenhouse", "name": "Greenhouse structures", "source": "tenant estate hierarchy", "evidence": "approved scene placeholder"},
        {"id": "soil-sensors", "name": "Soil sensors", "source": "digital twin or explicit unavailable state", "evidence": "simulation/configuration status"},
        {"id": "irrigation", "name": "Irrigation actuators", "source": "digital twin or explicit unavailable state", "evidence": "no automatic physical control"},
        {"id": "robots", "name": "Registered robot fleet", "source": "digital twin robot data", "evidence": "persisted simulation or configured state"},
    ],
    "data_sources": [
        "tenant-scoped estate hierarchy",
        "tenant-scoped digital-twin devices",
        "tenant-scoped zones",
        "persisted telemetry and audit records",
    ],
    "target_client": {
        "primary": "desktop Chromium",
        "secondary": "tablet browser",
        "minimum_viewport": {"width": 1024, "height": 768},
        "reduced_motion": "supported by explicit UI preference",
    },
    "visual_acceptance": {
        "must_distinguish": ["inferred", "surveyed", "imported", "simulation", "configured", "unavailable", "physically-verified"],
        "placeholder_policy": "Generic models remain visibly labeled and never imply exact physical equipment.",
        "control_policy": "Scene editing does not emit commands or alter canonical device configuration.",
    },
}

SCENE_ACCEPTANCE_CONTRACT = {
    "version": "1.0.0",
    "mode": "simulation-only",
    "phase_status": "software-complete-external-evidence-open",
    "demo_script": {
        "duration_minutes": "10-15",
        "document": "docs/day96_demo_script.md",
        "opening": "Present Aegis as software-first and simulation-only.",
        "flow": [
            "Authenticate and open the estate dashboard.",
            "Open 3D scene and distinguish layout preview from live twin.",
            "Create or clone a starter estate.",
            "Select and inspect hierarchy objects and canonical binding status.",
            "Stage and save an edit; demonstrate conflict/recovery behavior.",
            "Exit without implying physical control or survey precision.",
        ],
    },
    "capability_matrix": [
        {"capability": "Estate hierarchy authoring", "software_status": "verified", "hardware_status": "not-required"},
        {"capability": "Blueprint instantiate/clone/diff", "software_status": "verified", "hardware_status": "not-required"},
        {"capability": "Scene coordinate conversion", "software_status": "verified", "hardware_status": "survey-not-verified"},
        {"capability": "GeoJSON footprint import", "software_status": "verified", "hardware_status": "survey-not-verified"},
        {"capability": "Open-map geographic context", "software_status": "provider-configurable-maplibre-panel", "hardware_status": "tile-provider-and-attribution-review-required"},
        {"capability": "GLB/glTF catalog validation", "software_status": "verified", "hardware_status": "license-review-required"},
        {"capability": "Operational twin binding", "software_status": "verified", "hardware_status": "adapter-not-commissioned"},
        {"capability": "Browser performance baseline", "software_status": "desktop-chromium-measured", "hardware_status": "tablet-profile-open"},
        {"capability": "Tablet/touch acceptance", "software_status": "viewport-and-touch-guards-implemented", "hardware_status": "device-profile-not-measured"},
        {"capability": "Physical scene control", "software_status": "guarded", "hardware_status": "phase-12"},
    ],
    "scene_size_baseline": {
        "status": "desktop-chromium-measured",
        "target": {
            "hierarchy_nodes": 100,
            "visible_assets": 25,
            "scene_devices": 25,
        },
        "supported_client": {
            "primary": "desktop Chromium",
            "secondary": "tablet browser",
            "minimum_viewport": {"width": 1024, "height": 768},
        },
        "metrics": {
            "load_time_ms": "browser-dependent-not-exposed",
            "frame_rate_fps": "126",
            "memory_mb": "browser-api-not-exposed",
            "interaction_latency_ms": "228",
        },
        "budgets": {
            "initial_scene_load_ms": 3000,
            "interaction_latency_ms": 250,
            "minimum_frame_rate_fps": 30,
        },
    },
    "placeholder_inventory": [
        {
            "asset_id": "utility-vehicle",
            "status": "placeholder",
            "reason": "CC0 ToyCar illustration; not an exact estate vehicle",
        },
        {
            "asset_id": "service-truck",
            "status": "placeholder",
            "reason": "CC0 covered-car illustration; not an exact service truck",
        },
        {
            "asset_id": "equipment-crate",
            "status": "placeholder",
            "reason": "project-owned procedural equipment illustration",
        },
        {
            "asset_id": "fox-robot",
            "status": "placeholder",
            "reason": "project-owned procedural illustration, not a real registered robot",
        },
    ],
    "state_coverage": {
        "empty": "implemented",
        "loading": "implemented",
        "failed_model": "implemented",
        "offline": "implemented",
        "stale_data": "implemented",
        "low_performance": "classified-in-software-not-measured",
        "reduced_motion": "preference-supported-not-device-verified",
        "save_reload": "implemented",
        "conflict_recovery": "implemented",
        "import_export": "implemented",
    },
    "automated_acceptance": {
        "backend_estate_hierarchy": "passing",
        "frontend_scene_page": "passing",
        "frontend_estate_scene": "passing",
        "coordinate_round_trip": "passing",
        "tenant_isolation": "passing",
        "physical_hardware": "not-applicable",
    },
    "viewport_acceptance_matrix": [
        {"id": "1024-desktop", "width": 1024, "height": 768, "software_status": "profile-implemented"},
        {"id": "1280-desktop", "width": 1280, "height": 720, "software_status": "profile-implemented"},
        {"id": "1440-desktop", "width": 1440, "height": 900, "software_status": "profile-implemented"},
        {"id": "tablet", "width": 820, "height": 1180, "software_status": "touch-guards-implemented", "hardware_status": "device-not-measured"},
    ],
    "unsupported_workflows": [
        "physical hardware validation",
        "survey-grade coordinate precision",
        "licensed real-equipment model review",
        "measured browser frame rate and memory",
        "touch-device hardware automation",
    ],
}


def _record_estate_layout_action(db, actor, event_type: str, entity_type: str, entity_id, details: dict):
    return record_actor_audit_event(
        db, tenant_id_for(actor), actor, event_type, entity_type, entity_id, details,
        blockchain=get_blockchain_connector(),
    )


class EstateCreate(BaseModel):
    name: str
    description: str | None = None
    layout: Dict[str, Any] = {}


class EstateClone(BaseModel):
    name: str | None = None
    description: str | None = None


class EstateCategory(BaseModel):
    model_config = {"extra": "forbid"}

    id: str
    name: str
    node_types: List[str] = []
    metadata: Dict[str, Any] = {}


class EstateCategoriesUpdate(BaseModel):
    model_config = {"extra": "forbid"}

    categories: List[EstateCategory]


class SceneDocumentInstance(BaseModel):
    model_config = {"extra": "forbid"}

    id: str
    node_type: str
    name: str
    parent_id: str | None = None
    position: Dict[str, float]
    dimensions: Dict[str, float]
    metadata: Dict[str, Any] = {}


class SpatialProvenance(BaseModel):
    model_config = {"extra": "forbid"}

    status: str
    confidence: float
    source_name: str | None = None
    source_date: datetime | None = None
    reviewer: str | None = None


class SceneDocument(BaseModel):
    model_config = {"extra": "forbid"}

    schema_version: str
    estate_id: int
    name: str
    description: str | None = None
    coordinate_reference: Dict[str, Any]
    instances: List[SceneDocumentInstance]
    visibility: Dict[str, bool] = {}


class NodeCreate(BaseModel):
    node_type: str
    name: str
    parent_id: int | None = None
    description: str | None = None
    position: Dict[str, float] = {"x": 0.0, "y": 0.0, "z": 0.0}
    dimensions: Dict[str, float] = {"x": 10.0, "y": 3.0, "z": 10.0}
    metadata: Dict[str, Any] = {}


class NodeUpdate(BaseModel):
    expected_updated_at: datetime | None = None
    expected_canonical_twin_updated_at: datetime | None = None
    node_type: str | None = None
    provenance: SpatialProvenance | None = None
    metadata: Dict[str, Any] | None = None
    name: str | None = None
    description: str | None = None
    parent_id: int | None = None
    position: Dict[str, float] | None = None
    dimensions: Dict[str, float] | None = None
    orientation: Dict[str, float] | None = None
    spatial_status: str | None = None
    coordinate_system: str | None = None
    length_unit: str | None = None


class BlueprintInstantiate(BaseModel):
    name: str | None = None
    description: str | None = None


class BlueprintApply(BaseModel):
    model_config = {"extra": "forbid"}

    blueprint_id: str
    confirmed: bool = False
    expected_instance_version: str | None = None


class CoordinateReferenceUpdate(BaseModel):
    model_config = {"extra": "forbid"}

    frame: str
    origin: Dict[str, float] | None = None
    crs: str
    datum: str
    units: str = "m"
    axis_convention: str = "right-handed-y-up"
    conversion_method: str
    accuracy_m: float | None = None
    provenance: str
    source_name: str | None = None
    source_date: datetime | None = None
    reviewer: str | None = None


class LocalPointConvert(BaseModel):
    model_config = {"extra": "forbid"}

    points: List[Dict[str, float]]


class GeospatialPointConvert(BaseModel):
    model_config = {"extra": "forbid"}

    points: List[Dict[str, float]]


class GeoJsonImport(BaseModel):
    model_config = {"extra": "forbid"}

    geojson: Dict[str, Any]
    confirmed: bool = False


class SceneAssetValidate(BaseModel):
    model_config = {"extra": "forbid"}

    asset_id: str


class SceneAssetInstance(BaseModel):
    model_config = {"extra": "forbid"}

    asset_id: str
    canonical_twin_id: str | None = None
    name: str
    position: Dict[str, float] = {"x": 0.0, "y": 0.0, "z": 0.0}
    dimensions: Dict[str, float] | None = None


class AuthoringDraftSave(BaseModel):
    model_config = {"extra": "forbid"}

    draft: Dict[str, Any]
    expected_version: int | None = None


class ReusableBlueprintInstantiate(BaseModel):
    model_config = {"extra": "forbid"}

    name: str | None = None
    parent_id: int | None = None
    position: Dict[str, float] = {"x": 0.0, "y": 0.0, "z": 0.0}
    dimensions: Dict[str, float] | None = None


def tenant_id_for(user) -> int:
    return int(user.tenant_id if hasattr(user, "tenant_id") else user["tenant_id"])


def estate_dict(estate: Estate) -> dict:
    return {"id": estate.id, "tenant_id": estate.tenant_id, "name": estate.name, "description": estate.description, "layout": estate.layout or {}}


def node_dict(node: EstateNode) -> dict:
    return {
        "id": node.id, "estate_id": node.estate_id, "parent_id": node.parent_id,
        "node_type": node.node_type, "name": node.name, "description": node.description,
        "position": node.position or {}, "dimensions": node.dimensions or {}, "metadata": node.node_metadata or {},
        "updated_at": node.updated_at.isoformat() if node.updated_at else None,
    }


def _next_spatial_revision(current: datetime | None) -> datetime:
    now = datetime.utcnow()
    if current is not None and now <= current:
        return current + timedelta(microseconds=1)
    return now


def _validate_spatial_provenance(value: dict | SpatialProvenance | None) -> dict | None:
    if value is None:
        return None
    payload = value.model_dump(mode="json") if isinstance(value, SpatialProvenance) else dict(value)
    status = str(payload.get("status") or "").strip().lower()
    if status not in {"surveyed", "imported", "manual-estimate", "simulation-placeholder", "unknown"}:
        raise HTTPException(status_code=422, detail="provenance status must be surveyed, imported, manual-estimate, simulation-placeholder, or unknown")
    confidence = payload.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not math.isfinite(float(confidence)):
        raise HTTPException(status_code=422, detail="provenance confidence must be a finite number")
    if float(confidence) < 0 or float(confidence) > 1:
        raise HTTPException(status_code=422, detail="provenance confidence must be between 0 and 1")
    source_name = payload.get("source_name")
    if status in {"surveyed", "imported"} and (not isinstance(source_name, str) or not source_name.strip()):
        raise HTTPException(status_code=422, detail="surveyed and imported provenance require source_name")
    if source_name is not None:
        source_name = source_name.strip()
        if len(source_name) > 255:
            raise HTTPException(status_code=422, detail="provenance source_name must be no more than 255 characters")
        payload["source_name"] = source_name
    payload["status"] = status
    payload["confidence"] = float(confidence)
    return payload


def _validate_node_vector(value: dict | None, field: str, positive: bool = False) -> None:
    if value is None:
        return
    if set(value) != {"x", "y", "z"} or not all(math.isfinite(axis) for axis in value.values()):
        raise HTTPException(status_code=422, detail=f"{field} must contain finite x, y, and z values")
    if positive and any(axis <= 0 or axis > 1_000_000 for axis in value.values()):
        raise HTTPException(status_code=422, detail=f"{field} values must be greater than 0 and no greater than 1,000,000")
    if not positive and any(abs(axis) > 1_000_000 for axis in value.values()):
        raise HTTPException(status_code=422, detail=f"{field} values must be within +/- 1,000,000")


EARTH_RADIUS_M = 6_371_008.8


def _normalized_coordinate_reference(schema: CoordinateReferenceUpdate) -> dict:
    payload = schema.model_dump(mode="json")
    frame = str(payload["frame"]).strip()
    crs = str(payload["crs"]).strip()
    datum = str(payload["datum"]).strip()
    conversion_method = str(payload["conversion_method"]).strip()
    provenance = str(payload["provenance"]).strip().lower()
    if frame != "site-local":
        raise HTTPException(status_code=422, detail="coordinate frame must be site-local")
    if payload["units"] != "m":
        raise HTTPException(status_code=422, detail="coordinate units must be m")
    if payload["axis_convention"] != "right-handed-y-up":
        raise HTTPException(status_code=422, detail="axis convention must be right-handed-y-up")
    if crs not in {"EPSG:4326", "WGS84"}:
        raise HTTPException(status_code=422, detail="supported geospatial CRS is EPSG:4326 or WGS84")
    if datum.upper() not in {"WGS84"}:
        raise HTTPException(status_code=422, detail="supported geospatial datum is WGS84")
    if not conversion_method:
        raise HTTPException(status_code=422, detail="conversion_method is required")
    if provenance not in {"inferred", "surveyed", "imported", "unknown"}:
        raise HTTPException(status_code=422, detail="coordinate provenance must be inferred, surveyed, imported, or unknown")
    if provenance in {"surveyed", "imported"} and (
        not isinstance(payload.get("source_name"), str) or not payload["source_name"].strip()
    ):
        raise HTTPException(status_code=422, detail="surveyed and imported coordinate references require source_name")
    accuracy = payload.get("accuracy_m")
    if accuracy is not None:
        if isinstance(accuracy, bool) or not isinstance(accuracy, (int, float)) or not math.isfinite(float(accuracy)):
            raise HTTPException(status_code=422, detail="accuracy_m must be a finite number")
        if float(accuracy) < 0:
            raise HTTPException(status_code=422, detail="accuracy_m must be non-negative")
        payload["accuracy_m"] = float(accuracy)
    if payload["origin"] is not None:
        origin = payload["origin"]
        if set(origin) not in ({"latitude", "longitude"}, {"latitude", "longitude", "elevation_m"}):
            raise HTTPException(status_code=422, detail="coordinate origin must contain latitude and longitude, with optional elevation_m")
        latitude = origin["latitude"]
        longitude = origin["longitude"]
        elevation = origin.get("elevation_m", 0.0)
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)) for value in (latitude, longitude, elevation)):
            raise HTTPException(status_code=422, detail="coordinate origin values must be finite numbers")
        if not -90 <= float(latitude) <= 90 or not -180 <= float(longitude) <= 180:
            raise HTTPException(status_code=422, detail="coordinate origin latitude or longitude is out of range")
        payload["origin"] = {
            "latitude": float(latitude),
            "longitude": float(longitude),
            "elevation_m": float(elevation),
        }
    payload["frame"] = frame
    payload["crs"] = crs
    payload["datum"] = datum
    payload["conversion_method"] = conversion_method
    payload["provenance"] = provenance
    return payload


def _require_coordinate_origin(estate: Estate) -> dict:
    reference = (estate.layout or {}).get("coordinate_reference")
    if not isinstance(reference, dict) or not isinstance(reference.get("origin"), dict):
        raise HTTPException(status_code=409, detail="Set a coordinate reference origin before coordinate conversion")
    return reference


def _geospatial_to_local(reference: dict, point: dict) -> dict:
    origin = reference["origin"]
    latitude = point.get("latitude")
    longitude = point.get("longitude")
    elevation = point.get("elevation_m", origin.get("elevation_m", 0.0))
    if (
        isinstance(latitude, bool) or isinstance(longitude, bool) or isinstance(elevation, bool)
        or not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float))
        or not isinstance(elevation, (int, float))
        or not all(math.isfinite(float(value)) for value in (latitude, longitude, elevation))
    ):
        raise HTTPException(status_code=422, detail="geospatial points require finite latitude, longitude, and elevation_m")
    latitude = float(latitude)
    longitude = float(longitude)
    elevation = float(elevation)
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise HTTPException(status_code=422, detail="geospatial point latitude or longitude is out of range")
    origin_latitude = float(origin["latitude"])
    origin_longitude = float(origin["longitude"])
    origin_elevation = float(origin.get("elevation_m", 0.0))
    latitude_radians = math.radians(latitude)
    origin_latitude_radians = math.radians(origin_latitude)
    x = EARTH_RADIUS_M * math.radians(longitude - origin_longitude) * math.cos(origin_latitude_radians)
    z = EARTH_RADIUS_M * math.radians(latitude - origin_latitude)
    y = elevation - origin_elevation
    if any(abs(value) > 1_000_000 for value in (x, y, z)):
        raise HTTPException(status_code=422, detail="converted local point is outside the supported +/- 1,000,000 meter bounds")
    return {"x": x, "y": y, "z": z}


def _local_to_geospatial(reference: dict, point: dict) -> dict:
    origin = reference["origin"]
    values = (point.get("x"), point.get("y"), point.get("z"))
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) for value in values):
        raise HTTPException(status_code=422, detail="local points require finite x, y, and z values")
    x, y, z = (float(value) for value in values)
    if any(abs(value) > 1_000_000 for value in (x, y, z)):
        raise HTTPException(status_code=422, detail="local point is outside the supported +/- 1,000,000 meter bounds")
    origin_latitude = float(origin["latitude"])
    origin_longitude = float(origin["longitude"])
    origin_elevation = float(origin.get("elevation_m", 0.0))
    latitude = origin_latitude + math.degrees(z / EARTH_RADIUS_M)
    longitude = origin_longitude + math.degrees(x / (EARTH_RADIUS_M * math.cos(math.radians(origin_latitude))))
    elevation = origin_elevation + y
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise HTTPException(status_code=422, detail="converted geospatial point is out of range")
    return {"latitude": latitude, "longitude": longitude, "elevation_m": elevation}


def _validate_node_parent(db, estate_id: int, node_type: str, parent_id: int | None, node_id: int | None = None) -> None:
    normalized_type = str(node_type or "").strip().lower()
    if not normalized_type or len(normalized_type) > 64:
        raise HTTPException(status_code=422, detail="node_type must contain 1 to 64 characters")
    if not normalized_type.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(status_code=422, detail="node_type may contain letters, numbers, hyphens, and underscores")

    if parent_id is None:
        if node_id is not None:
            node = db.query(EstateNode).filter(
                EstateNode.id == node_id,
                EstateNode.estate_id == estate_id,
            ).first()
            if node is not None:
                node.node_type = normalized_type
        return

    parent = db.query(EstateNode).filter(
        EstateNode.id == parent_id,
        EstateNode.estate_id == estate_id,
    ).first()
    if not parent:
        raise HTTPException(status_code=400, detail="parent_id must reference a node in this site")
    if node_id is None:
        return

    ancestor_id = parent.id
    while ancestor_id is not None:
        if ancestor_id == node_id:
            raise HTTPException(status_code=400, detail="A hierarchy node cannot be moved inside itself or one of its descendants")
        ancestor = db.query(EstateNode.parent_id).filter(
            EstateNode.id == ancestor_id,
            EstateNode.estate_id == estate_id,
        ).first()
        ancestor_id = ancestor[0] if ancestor else None


@router.get("")
def list_estates(current_user=Depends(get_current_user), db=Depends(get_db)) -> List[dict]:
    return [estate_dict(row) for row in db.query(Estate).filter(Estate.tenant_id == tenant_id_for(current_user)).all()]


@router.get("/demo-contract")
def get_demonstration_scene_contract(current_user=Depends(get_current_user)) -> dict:
    """Return the versioned software-only demonstration scene acceptance contract."""
    tenant_id_for(current_user)
    return deepcopy(DEMONSTRATION_SCENE_CONTRACT)


@router.get("/acceptance")
def get_scene_acceptance(current_user=Depends(get_current_user)) -> dict:
    """Return test evidence, placeholders, baseline targets, and unsupported 6F claims."""
    tenant_id_for(current_user)
    return deepcopy(SCENE_ACCEPTANCE_CONTRACT)


@router.get("/assets")
def list_scene_assets(
    category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user=Depends(get_current_user),
) -> dict:
    tenant_id_for(current_user)
    normalized_category = category.strip().lower() if category is not None else None
    normalized_search = search.strip().lower() if search is not None else None
    assets = []
    for asset in SCENE_ASSETS.values():
        if normalized_category and asset["category"] != normalized_category:
            continue
        searchable = " ".join([
            asset["id"], asset["name"], asset["category"], asset["description"],
            asset["source"], asset["license"], asset["review_status"],
        ]).lower()
        if normalized_search and normalized_search not in searchable:
            continue
        assets.append(deepcopy(asset))
    return {
        "format_version": SCENE_ASSET_FORMAT_VERSION,
        "assets": assets,
        "optimization": {
            "texture_budget_policy": "max 32 MB per asset where a GLB contains textures",
            "lod_policy": "Use asset lod.high until reviewed lower-detail variants exist",
            "instancing_policy": "Use renderer instancing only for identical repeated geometry",
        },
        "fallback": "procedural",
    }


@router.get("/assets/{asset_id}")
def get_scene_asset(asset_id: str, current_user=Depends(get_current_user)) -> dict:
    tenant_id_for(current_user)
    asset = SCENE_ASSETS.get(asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Scene asset not found")
    return deepcopy(asset)


@router.post("/assets/validate")
def validate_scene_asset(
    schema: SceneAssetValidate,
    current_user=Depends(get_current_user),
) -> dict:
    tenant_id_for(current_user)
    asset = SCENE_ASSETS.get(schema.asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Scene asset not found")
    if asset["format"] == "procedural":
        return {
            "asset_id": asset["id"],
            "valid": True,
            "format": "procedural",
            "warnings": ["Procedural fallback requires no external model file."],
        }

    relative_url = unquote(str(asset["url"]))
    if (
        not (
            relative_url.startswith("/models/")
            or relative_url.startswith("/assets/polyhaven/")
            or relative_url.startswith("/assets/kenney/nature-kit/Models/GLTF format/")
        )
        or "?" in relative_url
        or "#" in relative_url
        or "\\" in relative_url
        or ".." in relative_url
    ):
        raise HTTPException(status_code=422, detail="Scene asset URL must resolve to a safe bundled public asset path")
    public_root = (Path(__file__).resolve().parents[2] / "frontend" / "public").resolve()
    model_path = (public_root / relative_url.lstrip("/")).resolve()
    try:
        model_path.relative_to(public_root)
    except ValueError:
        raise HTTPException(status_code=422, detail="Scene asset URL resolves outside the bundled public asset directory")
    if not model_path.is_file():
        raise HTTPException(status_code=422, detail="Scene asset file is missing")
    try:
        size = model_path.stat().st_size
    except OSError:
        raise HTTPException(status_code=422, detail="Scene asset file could not be read")
    if size <= 12:
        raise HTTPException(status_code=422, detail="Scene asset file is too small or malformed")
    if size > 64 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="Scene asset exceeds the 64 MB model size limit")
    model_format, raw_bounds = _validate_scene_model(model_path, public_root)
    source_bounds = _rotate_scene_bounds(
        raw_bounds,
        asset.get("model_orientation", {"x": 0, "y": 0, "z": 0}),
    )
    axes = ("x", "y", "z")
    source_dimensions = {
        axis: source_bounds["max"][index] - source_bounds["min"][index]
        for index, axis in enumerate(axes)
    }
    applied_uniform_scale = None
    if asset.get("scale_policy") == "uniform":
        target_dimensions = asset.get("dimensions_m", {})
        try:
            scale_factors = [
                float(target_dimensions[axis]) / source_dimensions[axis]
                for axis in axes
            ]
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            raise HTTPException(status_code=422, detail="Scene asset dimensions cannot be matched to model bounds")
        if (
            any(not math.isfinite(factor) or factor <= 0 or factor > 100 for factor in scale_factors)
            or max(scale_factors) - min(scale_factors) > max(scale_factors) * 0.02
        ):
            raise HTTPException(
                status_code=422,
                detail="Scene asset dimensions would distort the model or require an invalid scale",
            )
        applied_uniform_scale = sum(scale_factors) / len(scale_factors)

    return {
        "asset_id": asset["id"],
        "valid": True,
        "format": model_format,
        "size_bytes": size,
        "source_bounds_m": {
            "min": {axis: round(source_bounds["min"][index], 6) for index, axis in enumerate(axes)},
            "max": {axis: round(source_bounds["max"][index], 6) for index, axis in enumerate(axes)},
        },
        "source_dimensions_m": {
            axis: round(source_dimensions[axis], 6)
            for axis in axes
        },
        "applied_uniform_scale": round(applied_uniform_scale, 6) if applied_uniform_scale is not None else None,
        "warnings": [
            "Review source, scale/origin, textures, materials, and license before production use.",
        ] if asset["review_status"] == "placeholder" else [],
    }


@router.post("/{estate_id}/assets/{asset_id}/instances")
def instantiate_scene_asset(
    estate_id: int,
    asset_id: str,
    schema: SceneAssetInstance,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    if schema.asset_id != asset_id:
        raise HTTPException(status_code=422, detail="asset_id in the path and body must match")
    asset = SCENE_ASSETS.get(asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Scene asset not found")
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    name = schema.name.strip()
    canonical_twin_id = schema.canonical_twin_id.strip() if schema.canonical_twin_id else None
    if not name or len(name) > 255:
        raise HTTPException(status_code=422, detail="name must contain 1 to 255 non-whitespace characters")
    if canonical_twin_id is not None and (not canonical_twin_id or len(canonical_twin_id) > 100):
        raise HTTPException(status_code=422, detail="canonical_twin_id must contain 1 to 100 characters")
    if asset["category"] in OPERATIONAL_SCENE_ASSET_CATEGORIES and canonical_twin_id is None:
        raise HTTPException(status_code=422, detail="Operational scene assets require a canonical_twin_id")
    if asset["category"] in OPERATIONAL_SCENE_ASSET_CATEGORIES:
        device_query = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.tenant_id == tenant_id_for(current_user),
        )
        device = device_query.filter(DigitalTwinDevice.device_id == canonical_twin_id).first()
        if device is None and canonical_twin_id.isdecimal():
            device = device_query.filter(DigitalTwinDevice.id == int(canonical_twin_id)).first()
        if device is None:
            raise HTTPException(status_code=422, detail="canonical_twin_id must reference a device in the current tenant")
        supported_kinds = asset.get("supported_kinds", [])
        if supported_kinds and str(device.kind).lower() not in {kind.lower() for kind in supported_kinds}:
            raise HTTPException(status_code=422, detail="canonical_twin_id has a device kind unsupported by this model")
    _validate_node_vector(schema.position, "position")
    dimensions = deepcopy(schema.dimensions or asset["dimensions_m"])
    _validate_node_vector(dimensions, "dimensions", positive=True)

    metadata = {
        "spatial_status": "inferred",
        "coordinate_system": "site-local",
        "length_unit": "m",
        "orientation": deepcopy(asset["orientation"]),
        "canonical_asset_id": asset["id"],
        "scene_asset": {
            "id": asset["id"],
            "version": asset["version"],
            "format": asset["format"],
            "url": asset["url"],
            "source": asset["source"],
            "review_status": asset["review_status"],
            "license": asset["license"],
        },
        "live_device": False,
    }
    if "model_orientation" in asset:
        metadata["scene_asset"]["model_orientation"] = deepcopy(asset["model_orientation"])
    if asset.get("source_url"):
        metadata["scene_asset"]["source_url"] = asset["source_url"]
    if asset.get("license_url"):
        metadata["scene_asset"]["license_url"] = asset["license_url"]
    if canonical_twin_id is not None:
        metadata["canonical_twin_id"] = canonical_twin_id
    node = EstateNode(
        estate_id=estate.id,
        parent_id=None,
        node_type=asset["category"],
        name=name,
        description=asset["description"],
        position=deepcopy(schema.position),
        dimensions=dimensions,
        node_metadata=metadata,
    )
    db.add(node)
    db.flush()
    _record_estate_layout_action(
        db, current_user, "estate_scene_asset_instantiated", "estate_node", node.id,
        {
            "estate_id": estate.id,
            "asset_id": asset["id"],
            "asset_version": asset["version"],
            "canonical_twin_id": canonical_twin_id,
            "review_status": asset["review_status"],
        },
    )
    db.commit()
    db.refresh(node)
    return get_estate_tree(estate.id, current_user, db)


@router.get("/{estate_id}/coordinate-reference")
def get_estate_coordinate_reference(estate_id: int, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    return {
        "estate_id": estate.id,
        "coordinate_reference": deepcopy((estate.layout or {}).get("coordinate_reference")),
    }


@router.put("/{estate_id}/coordinate-reference")
def update_estate_coordinate_reference(
    estate_id: int,
    schema: CoordinateReferenceUpdate,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    reference = _normalized_coordinate_reference(schema)
    estate.layout = {
        **deepcopy(estate.layout or {}),
        "coordinate_reference": reference,
    }
    db.commit()
    db.refresh(estate)
    _record_estate_layout_action(
        db, current_user, "estate_coordinate_reference_updated", "estate", estate.id,
        {"coordinate_reference": reference},
    )
    db.commit()
    return {"estate_id": estate.id, "coordinate_reference": reference}


@router.post("/{estate_id}/coordinates/geospatial-to-local")
def convert_geospatial_to_local(
    estate_id: int,
    schema: GeospatialPointConvert,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    if not schema.points:
        raise HTTPException(status_code=422, detail="points must contain at least one point")
    reference = _require_coordinate_origin(estate)
    return {
        "estate_id": estate.id,
        "coordinate_reference": deepcopy(reference),
        "points": [_geospatial_to_local(reference, point) for point in schema.points],
    }


@router.post("/{estate_id}/coordinates/local-to-geospatial")
def convert_local_to_geospatial(
    estate_id: int,
    schema: LocalPointConvert,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    if not schema.points:
        raise HTTPException(status_code=422, detail="points must contain at least one point")
    reference = _require_coordinate_origin(estate)
    return {
        "estate_id": estate.id,
        "coordinate_reference": deepcopy(reference),
        "points": [_local_to_geospatial(reference, point) for point in schema.points],
    }


@router.post("/{estate_id}/geojson/import")
def import_estate_geojson(
    estate_id: int,
    schema: GeoJsonImport,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    if not schema.confirmed:
        raise HTTPException(status_code=422, detail="GeoJSON import requires explicit confirmation")
    if db.query(EstateNode.id).filter(EstateNode.estate_id == estate.id).first():
        raise HTTPException(status_code=409, detail="GeoJSON import requires a blank target estate")
    reference = _require_coordinate_origin(estate)

    document = schema.geojson
    document_type = document.get("type")
    if document_type == "FeatureCollection":
        features = document.get("features")
        if not isinstance(features, list):
            raise HTTPException(status_code=422, detail="GeoJSON FeatureCollection features must be a list")
    elif document_type == "Feature":
        features = [document]
    else:
        raise HTTPException(status_code=422, detail="GeoJSON import requires Feature or FeatureCollection")
    if not features:
        raise HTTPException(status_code=422, detail="GeoJSON import contains no features")

    crs = document.get("crs")
    if crs is not None:
        crs_name = crs if isinstance(crs, str) else (
            crs.get("properties", {}).get("name") if isinstance(crs, dict) else None
        )
        if crs_name not in (None, "EPSG:4326", "urn:ogc:def:crs:EPSG::4326", "WGS84"):
            raise HTTPException(status_code=422, detail="unsupported GeoJSON CRS; use EPSG:4326/WGS84")

    source_name = reference.get("source_name") or reference.get("source")
    if reference["provenance"] in {"surveyed", "imported"} and not source_name:
        raise HTTPException(status_code=422, detail="surveyed or imported coordinate reference requires source_name")
    confidence = reference.get("accuracy_m")
    confidence = 1.0 if confidence is None else max(0.0, min(1.0, 1.0 - (float(confidence) / 100.0)))

    created = []
    for feature_index, feature in enumerate(features):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise HTTPException(status_code=422, detail="GeoJSON collection entries must be Features")
        geometry = feature.get("geometry")
        properties = feature.get("properties") if isinstance(feature.get("properties"), dict) else {}
        if not isinstance(geometry, dict):
            raise HTTPException(status_code=422, detail="GeoJSON Feature geometry is required")
        geometry_type = geometry.get("type")
        coordinates = geometry.get("coordinates")

        polygons = []
        if geometry_type == "Polygon":
            polygons = [coordinates]
        elif geometry_type == "MultiPolygon":
            polygons = coordinates if isinstance(coordinates, list) else []
        elif geometry_type == "Point":
            polygons = None
        else:
            raise HTTPException(status_code=422, detail=f"unsupported GeoJSON geometry type: {geometry_type}")

        local_points = []
        if polygons is not None:
            for polygon in polygons:
                if not isinstance(polygon, list) or not polygon:
                    raise HTTPException(status_code=422, detail="GeoJSON polygon coordinates are required")
                ring = polygon[0] if isinstance(polygon[0], list) else None
                if not isinstance(ring, list) or not ring:
                    raise HTTPException(status_code=422, detail="GeoJSON polygon exterior ring is required")
                for coordinate in ring:
                    if not isinstance(coordinate, list) or len(coordinate) < 2:
                        raise HTTPException(status_code=422, detail="GeoJSON polygon coordinates require longitude and latitude")
                    local_points.append(_geospatial_to_local(reference, {
                        "latitude": coordinate[1],
                        "longitude": coordinate[0],
                        "elevation_m": (
                            float(coordinate[2])
                            if len(coordinate) > 2
                            and isinstance(coordinate[2], (int, float))
                            and not isinstance(coordinate[2], bool)
                            else float(reference["origin"].get("elevation_m", 0.0))
                        ),
                    }))
        else:
            if not isinstance(coordinates, list) or len(coordinates) < 2:
                raise HTTPException(status_code=422, detail="GeoJSON Point coordinates require longitude and latitude")
            local_points.append(_geospatial_to_local(reference, {
                "latitude": coordinates[1],
                "longitude": coordinates[0],
                "elevation_m": (
                    float(coordinates[2])
                    if len(coordinates) > 2
                    and isinstance(coordinates[2], (int, float))
                    and not isinstance(coordinates[2], bool)
                    else float(reference["origin"].get("elevation_m", 0.0))
                ),
            }))
        if not local_points:
            raise HTTPException(status_code=422, detail="GeoJSON feature contains no usable coordinates")

        xs = [point["x"] for point in local_points]
        ys = [point["y"] for point in local_points]
        zs = [point["z"] for point in local_points]
        kind = str(properties.get("kind") or properties.get("category") or "").strip().lower()
        requested_type = str(properties.get("node_type") or "").strip().lower()
        if kind in {"building", "structure"} or requested_type in {"building", "structure", "greenhouse"}:
            node_type = requested_type or "building"
        elif kind in {"terrain", "site-boundary", "zone"} or requested_type:
            node_type = requested_type or "zone"
        else:
            node_type = "zone"

        name = str(properties.get("name") or properties.get("title") or f"Imported feature {feature_index + 1}").strip()
        if not name or len(name) > 255:
            raise HTTPException(status_code=422, detail="imported feature name must contain 1 to 255 non-whitespace characters")
        if geometry_type == "Point":
            radius = properties.get("radius_m", 0.5)
            if isinstance(radius, bool) or not isinstance(radius, (int, float)) or not math.isfinite(float(radius)) or float(radius) <= 0:
                raise HTTPException(status_code=422, detail="GeoJSON Point radius_m must be a positive finite number")
            dimensions = {"x": float(radius) * 2, "y": float(radius) * 2, "z": float(radius) * 2}
        else:
            dimensions = {
                "x": max(0.1, max(xs) - min(xs)),
                "y": max(0.3, float(properties.get("height_m", 0.3)) if isinstance(properties.get("height_m", 0.3), (int, float)) and not isinstance(properties.get("height_m", 0.3), bool) else 0.3),
                "z": max(0.1, max(zs) - min(zs)),
            }
        position = {
            "x": sum(xs) / len(xs),
            "y": sum(ys) / len(ys),
            "z": sum(zs) / len(zs),
        }
        _validate_node_vector(position, "position")
        _validate_node_vector(dimensions, "dimensions", positive=True)

        provenance = {
            "status": "imported",
            "confidence": confidence,
            "source_name": source_name,
            "source_date": reference.get("source_date"),
            "reviewer": reference.get("reviewer"),
        }
        metadata = {
            "spatial_status": "imported",
            "coordinate_system": "site-local",
            "length_unit": "m",
            "provenance": provenance,
            "geojson": {
                "geometry_type": geometry_type,
                "properties": deepcopy(properties),
            },
        }
        node = EstateNode(
            estate_id=estate.id,
            parent_id=None,
            node_type=node_type,
            name=name,
            description=str(properties.get("description")).strip() if isinstance(properties.get("description"), str) else None,
            position=position,
            dimensions=dimensions,
            node_metadata=metadata,
        )
        db.add(node)
        db.flush()
        created.append(node)

    estate.layout = {
        **deepcopy(estate.layout or {}),
        "geojson_import": {
            "feature_count": len(created),
            "geometry_types": sorted({node.node_metadata["geojson"]["geometry_type"] for node in created}),
            "source_name": source_name,
        },
    }
    db.commit()
    db.refresh(estate)
    _record_estate_layout_action(
        db, current_user, "estate_geojson_imported", "estate", estate.id,
        {"feature_count": len(created), "node_ids": [node.id for node in created], "source_name": source_name},
    )
    db.commit()
    return get_estate_tree(estate.id, current_user, db)


@router.post("")
def create_estate(schema: EstateCreate, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    estate = Estate(tenant_id=tenant_id_for(current_user), **schema.dict())
    db.add(estate)
    db.flush()
    _record_estate_layout_action(
        db, current_user, "estate_created", "estate", estate.id,
        {"name": estate.name, "description": estate.description, "layout": estate.layout or {}},
    )
    db.refresh(estate)
    return estate_dict(estate)


@router.get("/templates")
def list_site_blueprints(current_user=Depends(get_current_user)) -> List[dict]:
    """List available starter blueprints without exposing mutable registry data."""
    tenant_id_for(current_user)
    return [
        {
            "id": blueprint["id"],
            "version": blueprint["version"],
            "category": blueprint["category"],
            "name": blueprint["name"],
            "description": blueprint["description"],
            "layout": deepcopy(blueprint["layout"]),
            "node_count": len(blueprint["nodes"]),
        }
        for blueprint in SITE_BLUEPRINTS.values()
    ]


@router.get("/blueprints")
def list_reusable_blueprints(
    category: str | None = Query(default=None),
    current_user=Depends(get_current_user),
) -> List[dict]:
    """List categorized reusable building, zone, and asset blueprint definitions."""
    tenant_id_for(current_user)
    normalized_category = category.strip().lower() if category is not None else None
    if normalized_category:
        if normalized_category not in {"building", "zone", "asset"}:
            raise HTTPException(status_code=422, detail="blueprint category must be building, zone, or asset")
    return [
        {
            "id": blueprint["id"],
            "version": blueprint["version"],
            "category": blueprint["category"],
            "name": blueprint["name"],
            "description": blueprint["description"],
            "node_type": blueprint["node_type"],
            "dimensions": deepcopy(blueprint["dimensions"]),
            "model_reference": deepcopy(blueprint["model_reference"]),
            "metadata": deepcopy(blueprint["metadata"]),
            "units": blueprint["units"],
        }
        for blueprint in REUSABLE_BLUEPRINTS.values()
        if normalized_category is None or blueprint["category"] == normalized_category
    ]


@router.get("/blueprints/{blueprint_id}")
def get_reusable_blueprint(blueprint_id: str, current_user=Depends(get_current_user)) -> dict:
    tenant_id_for(current_user)
    blueprint = REUSABLE_BLUEPRINTS.get(blueprint_id)
    if not blueprint:
        raise HTTPException(status_code=404, detail="Reusable blueprint not found")
    return {
        "id": blueprint["id"],
        "version": blueprint["version"],
        "category": blueprint["category"],
        "name": blueprint["name"],
        "description": blueprint["description"],
        "node_type": blueprint["node_type"],
        "dimensions": deepcopy(blueprint["dimensions"]),
        "model_reference": deepcopy(blueprint["model_reference"]),
        "metadata": deepcopy(blueprint["metadata"]),
        "units": blueprint["units"],
    }


@router.post("/templates/{template_id}/instantiate")
def instantiate_site_blueprint(
    template_id: str,
    schema: BlueprintInstantiate,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    """Create an independently editable tenant estate from a versioned blueprint."""
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    blueprint = SITE_BLUEPRINTS.get(template_id)
    if not blueprint:
        raise HTTPException(status_code=404, detail="Site blueprint not found")

    name = schema.name.strip() if schema.name is not None else None
    description = schema.description.strip() if schema.description is not None else None
    if schema.name is not None and (not name or len(name) > 255):
        raise HTTPException(status_code=422, detail="name must contain 1 to 255 non-whitespace characters")
    if schema.description is not None and (not description or len(description) > 500):
        raise HTTPException(status_code=422, detail="description must contain 1 to 500 non-whitespace characters")

    estate = Estate(
        tenant_id=tenant_id_for(current_user),
        name=name or blueprint["name"],
        description=description or blueprint["description"],
        layout={
            **deepcopy(blueprint["layout"]),
            "blueprint": {"id": blueprint["id"], "version": blueprint["version"], "category": blueprint["category"]},
        },
    )
    db.add(estate)
    db.flush()

    created_nodes = []
    for node_spec in blueprint["nodes"]:
        parent_index = node_spec.get("parent_index")
        parent_id = created_nodes[parent_index].id if parent_index is not None else None
        metadata = deepcopy(node_spec.get("metadata") or {})
        metadata.update({"spatial_status": "inferred", "coordinate_system": "site-local", "length_unit": "m"})
        node = EstateNode(
            estate_id=estate.id,
            parent_id=parent_id,
            node_type=node_spec["node_type"],
            name=node_spec["name"],
            description=node_spec.get("description"),
            position=deepcopy(node_spec["position"]),
            dimensions=deepcopy(node_spec["dimensions"]),
            node_metadata=metadata,
        )
        db.add(node)
        db.flush()
        created_nodes.append(node)

    _record_estate_layout_action(
        db, current_user, "estate_blueprint_instantiated", "estate", estate.id,
        {"name": estate.name, "blueprint_id": blueprint["id"], "blueprint_version": blueprint["version"], "node_count": len(created_nodes)},
    )
    return get_estate_tree(estate.id, current_user, db)


@router.post("/{estate_id}/blueprints/{blueprint_id}/instantiate")
def instantiate_reusable_blueprint(
    estate_id: int,
    blueprint_id: str,
    schema: ReusableBlueprintInstantiate,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    """Create a visual hierarchy node from a reusable blueprint without live device state."""
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    blueprint = REUSABLE_BLUEPRINTS.get(blueprint_id)
    if not blueprint:
        raise HTTPException(status_code=404, detail="Reusable blueprint not found")

    name = schema.name.strip() if schema.name is not None else blueprint["name"]
    if not name or len(name) > 255:
        raise HTTPException(status_code=422, detail="name must contain 1 to 255 non-whitespace characters")
    dimensions = deepcopy(schema.dimensions or blueprint["dimensions"])
    _validate_node_vector(schema.position, "position")
    _validate_node_vector(dimensions, "dimensions", positive=True)
    _validate_node_parent(db, estate.id, blueprint["node_type"], schema.parent_id)

    metadata = deepcopy(blueprint["metadata"])
    metadata.update({
        "spatial_status": "inferred",
        "coordinate_system": "site-local",
        "length_unit": blueprint["units"],
        "blueprint": {"id": blueprint["id"], "version": blueprint["version"], "category": blueprint["category"]},
        "model_reference": deepcopy(blueprint["model_reference"]),
        "expected_telemetry": deepcopy(metadata.get("expected_telemetry") or []),
        "capabilities": deepcopy(metadata.get("capabilities") or []),
        "live_device": False,
    })
    node = EstateNode(
        estate_id=estate.id,
        parent_id=schema.parent_id,
        node_type=blueprint["node_type"],
        name=name,
        description=blueprint["description"],
        position=deepcopy(schema.position),
        dimensions=dimensions,
        node_metadata=metadata,
    )
    db.add(node)
    db.flush()
    _record_estate_layout_action(
        db, current_user, "estate_reusable_blueprint_instantiated", "estate_node", node.id,
        {
            "estate_id": estate.id,
            "blueprint_id": blueprint["id"],
            "blueprint_version": blueprint["version"],
            "blueprint_category": blueprint["category"],
            "live_device": False,
        },
    )
    db.commit()
    db.refresh(node)
    return get_estate_tree(estate.id, current_user, db)


def _ensure_three_acre_real_assets(db: Any, estate: Estate) -> int:
    """Seed reviewed 3D assets and twin links for the demo estate without duplicating nodes."""
    asset_specs = (
        {
            "asset_id": "modular-factory-facade",
            "name": "Poly Haven Factory Facade (sample)",
            "node_type": "building",
            "position": {"x": -35, "y": 0, "z": 5},
            "canonical_twin_id": None,
        },
        {
            "asset_id": "polyhaven-exterior-aircon-unit",
            "name": "Exterior HVAC Unit",
            "node_type": "equipment",
            "position": {"x": 12, "y": 0.928, "z": -6},
            "canonical_twin_id": "estate-hvac-unit-1",
        },
        {
            "asset_id": "polyhaven-portable-generator",
            "name": "Portable Generator",
            "node_type": "equipment",
            "position": {"x": 16, "y": 0.577, "z": 8},
            "canonical_twin_id": "estate-generator-1",
        },
        {
            "asset_id": "polyhaven-security-camera-01",
            "name": "Perimeter Camera Model",
            "node_type": "sensor",
            "position": {"x": -12, "y": 2.5, "z": -8},
            "canonical_twin_id": "perimeter-camera-1",
        },
        {
            "asset_id": "polyhaven-covered-car",
            "name": "Covered Utility Car",
            "node_type": "vehicle",
            "position": {"x": 8, "y": 1.411, "z": 12},
            "canonical_twin_id": "estate-covered-car-1",
        },
        {
            "asset_id": "kenney-oak-tree",
            "name": "Estate Oak",
            "node_type": "landscape",
            "position": {"x": -35, "y": 0, "z": -30},
            "canonical_twin_id": None,
        },
        {
            "asset_id": "kenney-pine-tree",
            "name": "North Perimeter Pine",
            "node_type": "landscape",
            "position": {"x": 60, "y": 0, "z": -37},
            "canonical_twin_id": None,
        },
        {
            "asset_id": "kenney-large-bush",
            "name": "Garden Boundary Bush",
            "node_type": "landscape",
            "position": {"x": -56, "y": 0, "z": -25},
            "canonical_twin_id": None,
        },
        {
            "asset_id": "kenney-large-rock",
            "name": "East Boundary Rock",
            "node_type": "landscape",
            "position": {"x": 62, "y": 0, "z": 37},
            "canonical_twin_id": None,
        },
        {
            "asset_id": "kenney-corn-stage-c",
            "name": "Garden Corn Plant",
            "node_type": "landscape",
            "position": {"x": -48, "y": 0, "z": -30},
            "canonical_twin_id": None,
        },
        {
            "asset_id": "kenney-wheat-stage-b",
            "name": "Grain Field Wheat Plant",
            "node_type": "landscape",
            "position": {"x": 44, "y": 0, "z": 15},
            "canonical_twin_id": None,
        },
    )

    for spec in asset_specs:
        asset = SCENE_ASSETS.get(spec["asset_id"])
        if not asset:
            continue
        existing_node = db.query(EstateNode).filter(
            EstateNode.estate_id == estate.id,
            EstateNode.name == spec["name"],
        ).first()
        twin = None
        if spec["canonical_twin_id"]:
            twin = db.query(DigitalTwinDevice).filter(
                DigitalTwinDevice.tenant_id == estate.tenant_id,
                DigitalTwinDevice.device_id == spec["canonical_twin_id"],
            ).first()
        position = deepcopy(twin.position) if twin and twin.position else deepcopy(spec["position"])
        metadata = {
            "spatial_status": "inferred",
            "coordinate_system": "site-local",
            "length_unit": "m",
            "orientation": deepcopy(asset["orientation"]),
            "canonical_asset_id": asset["id"],
            "scene_asset": {
                "id": asset["id"],
                "version": asset["version"],
                "format": asset["format"],
                "url": asset["url"],
                "source": asset["source"],
                "review_status": asset["review_status"],
                "license": asset["license"],
            },
            "live_device": twin is not None,
        }
        if "model_orientation" in asset:
            metadata["scene_asset"]["model_orientation"] = deepcopy(asset["model_orientation"])
        if asset.get("source_url"):
            metadata["scene_asset"]["source_url"] = asset["source_url"]
        if asset.get("license_url"):
            metadata["scene_asset"]["license_url"] = asset["license_url"]
        if twin is not None:
            metadata["canonical_twin_id"] = twin.device_id

        if existing_node:
            existing_node.node_type = spec["node_type"]
            existing_node.position = position
            existing_node.dimensions = deepcopy(asset["dimensions_m"])
            existing_node.node_metadata = metadata
        else:
            db.add(EstateNode(
                estate_id=estate.id,
                parent_id=None,
                node_type=spec["node_type"],
                name=spec["name"],
                description=asset["description"],
                position=position,
                dimensions=deepcopy(asset["dimensions_m"]),
                node_metadata=metadata,
            ))
    db.flush()
    return len(asset_specs)


@router.post("/template/three-acre")
def create_three_acre_template(current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    """Create the measured demonstration estate once for the current tenant."""
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    tenant_id = tenant_id_for(current_user)
    existing = db.query(Estate).filter(Estate.tenant_id == tenant_id).first()
    if existing:
        estate_layout = deepcopy(existing.layout or {})
        if (
            existing.name == "Aegis 3-Acre Innovation Estate"
            and estate_layout.get("origin") == "southwest_corner"
        ):
            estate_layout["origin"] = "site_center"
        estate_layout["coordinate_reference"] = {
            "frame": "site-local",
            "origin": {"latitude": 12.9716, "longitude": 77.5946, "elevation_m": 920.0},
            "crs": "EPSG:4326",
            "datum": "WGS84",
            "units": "m",
            "axis_convention": "right-handed-y-up",
            "conversion_method": "equirectangular local tangent plane",
            "accuracy_m": 1000.0,
            "provenance": "inferred",
            "source_name": "Aegis browser demonstration context",
        }
        existing.layout = estate_layout
        db.flush()
        _ensure_three_acre_real_assets(db, existing)
        db.commit()
        db.refresh(existing)
        return get_estate_tree(existing.id, current_user, db)

    estate = Estate(
        tenant_id=tenant_id,
        name="Aegis 3-Acre Innovation Estate",
        description="135 m x 90 m software-first estate digital twin",
        layout={
            **deepcopy(THREE_ACRE_LAYOUT),
            "coordinate_reference": {
                "frame": "site-local",
                "origin": {"latitude": 12.9716, "longitude": 77.5946, "elevation_m": 920.0},
                "crs": "EPSG:4326",
                "datum": "WGS84",
                "units": "m",
                "axis_convention": "right-handed-y-up",
                "conversion_method": "equirectangular local tangent plane",
                "accuracy_m": 1000.0,
                "provenance": "inferred",
                "source_name": "Aegis browser demonstration context",
            },
        },
    )
    db.add(estate)
    db.flush()
    nodes = []
    for node_type, name, parent_id, position, dimensions in THREE_ACRE_TEMPLATE:
        node = EstateNode(
            estate_id=estate.id, node_type=node_type, name=name,
            parent_id=parent_id, position=position, dimensions=dimensions,
        )
        db.add(node)
        db.flush()
        nodes.append(node)

    research_zone = nodes[2]
    building = EstateNode(
        estate_id=estate.id, parent_id=research_zone.id, node_type="building",
        name="R&D Laboratory and Workshop", position={"x": -35, "y": 4, "z": 5},
        dimensions={"x": 33, "y": 8, "z": 21},
    )
    db.add(building)
    db.flush()
    for name, position, dimensions in [
        ("Software Development Lab", {"x": -43, "y": 4, "z": 7}, {"x": 14, "y": 4, "z": 10}),
        ("Additive Manufacturing Room", {"x": -28, "y": 4, "z": 7}, {"x": 14, "y": 4, "z": 10}),
        ("Server and Control Room", {"x": -35, "y": 4, "z": 15}, {"x": 25, "y": 4, "z": 6}),
    ]:
        db.add(EstateNode(
            estate_id=estate.id, parent_id=building.id, node_type="room",
            name=name, position=position, dimensions=dimensions,
        ))
    db.flush()
    real_asset_count = _ensure_three_acre_real_assets(db, estate)
    _record_estate_layout_action(
        db, current_user, "estate_template_created", "estate", estate.id,
        {"name": estate.name, "node_count": len(THREE_ACRE_TEMPLATE) + 4 + real_asset_count,
         "layout": estate.layout},
    )
    return get_estate_tree(estate.id, current_user, db)


@router.get("/{estate_id}/scene-document")
def export_scene_document(estate_id: int, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    nodes = db.query(EstateNode).filter(EstateNode.estate_id == estate.id).order_by(EstateNode.id).all()
    explicit_values = [
        ((node.node_metadata or {}).get("provenance") or {})
        for node in nodes
        if (node.node_metadata or {}).get("provenance")
    ]
    explicit_statuses = {str(value.get("status") or "unknown").lower() for value in explicit_values}
    if explicit_statuses == {"surveyed"}:
        document_provenance = "surveyed"
    elif explicit_statuses == {"imported"}:
        document_provenance = "imported"
    elif explicit_statuses:
        document_provenance = "unknown"
    else:
        spatial_statuses = {
            str((node.node_metadata or {}).get("spatial_status") or "unknown").lower()
            for node in nodes
        }
        if spatial_statuses == {"surveyed"}:
            document_provenance = "surveyed"
        elif spatial_statuses == {"imported"}:
            document_provenance = "imported"
        elif spatial_statuses and spatial_statuses.issubset({"inferred", "unknown"}):
            document_provenance = "inferred" if "inferred" in spatial_statuses else "unknown"
        else:
            document_provenance = "unknown"
    return {
        "schema_version": "1.0",
        "estate_id": estate.id,
        "name": estate.name,
        "description": estate.description,
        "coordinate_reference": {
            "frame": "site-local",
            "units": "m",
            "axis_convention": "right-handed-y-up",
            "origin": (estate.layout or {}).get("origin"),
            "crs": (estate.layout or {}).get("crs"),
            "provenance": document_provenance,
        },
        "instances": [
            {
                "id": f"estate-node-{node.id}",
                "node_type": node.node_type,
                "name": node.name,
                "parent_id": f"estate-node-{node.parent_id}" if node.parent_id is not None else None,
                "position": deepcopy(node.position or {}),
                "dimensions": deepcopy(node.dimensions or {}),
                "metadata": deepcopy(node.node_metadata or {}),
            }
            for node in nodes
        ],
        "visibility": {"zones": True, "labels": True, "grid": True},
    }


@router.post("/{estate_id}/scene-document/import")
def import_scene_document(estate_id: int, document: SceneDocument, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    if document.schema_version != "1.0":
        raise HTTPException(status_code=422, detail="Unsupported scene document schema_version")
    if document.estate_id != estate.id:
        raise HTTPException(status_code=422, detail="Scene document estate_id does not match the target estate")
    if db.query(EstateNode.id).filter(EstateNode.estate_id == estate.id).first():
        raise HTTPException(status_code=409, detail="Scene document import requires a blank target estate")

    coordinate_reference = document.coordinate_reference
    required = {"frame", "units", "axis_convention", "origin", "crs", "provenance"}
    if set(coordinate_reference) != required:
        raise HTTPException(status_code=422, detail="coordinate_reference must contain frame, units, axis_convention, origin, crs, and provenance")
    if coordinate_reference["units"] != "m" or coordinate_reference["axis_convention"] != "right-handed-y-up":
        raise HTTPException(status_code=422, detail="Unsupported scene coordinate reference")
    if coordinate_reference["provenance"] not in {"inferred", "surveyed", "imported", "unknown"}:
        raise HTTPException(status_code=422, detail="coordinate_reference provenance must be inferred, surveyed, imported, or unknown")

    ids = [instance.id for instance in document.instances]
    if len(ids) != len(set(ids)):
        raise HTTPException(status_code=422, detail="Scene document contains duplicate instance ids")

    by_id = {instance.id: instance for instance in document.instances}
    visiting = set()
    visited = set()
    ordered_ids = []

    def visit(instance_id: str) -> None:
        if instance_id in visited:
            return
        if instance_id in visiting:
            raise HTTPException(status_code=422, detail="Scene document contains a parent cycle")
        visiting.add(instance_id)
        instance = by_id[instance_id]
        if instance.parent_id is not None:
            if instance.parent_id not in by_id:
                raise HTTPException(status_code=422, detail="Scene document parent_id does not reference an instance in the document")
            visit(instance.parent_id)
        visiting.remove(instance_id)
        visited.add(instance_id)
        ordered_ids.append(instance_id)

    for instance in document.instances:
        visit(instance.id)

    id_map = {}
    for instance_id in ordered_ids:
        instance = by_id[instance_id]
        if not instance.id.startswith("estate-node-"):
            raise HTTPException(status_code=422, detail="Scene instance ids must use the estate-node stable-id format")
        node_type = instance.node_type.strip().lower()
        _validate_node_parent(db, estate.id, node_type, None)
        _validate_node_vector(instance.position, "position")
        _validate_node_vector(instance.dimensions, "dimensions", positive=True)
        metadata = deepcopy(instance.metadata)
        if "provenance" in metadata:
            metadata["provenance"] = _validate_spatial_provenance(metadata["provenance"])

        parent_id = None
        if instance.parent_id is not None:
            parent_id = id_map.get(instance.parent_id)

        node = EstateNode(
            estate_id=estate.id,
            parent_id=parent_id,
            node_type=node_type,
            name=instance.name.strip(),
            position=deepcopy(instance.position),
            dimensions=deepcopy(instance.dimensions),
            node_metadata=metadata,
        )
        if not node.name or len(node.name) > 255:
            raise HTTPException(status_code=422, detail="instance name must contain 1 to 255 non-whitespace characters")
        db.add(node)
        db.flush()
        id_map[instance.id] = node.id

    estate.layout = {
        **deepcopy(estate.layout or {}),
        "scene_document": {
            "schema_version": document.schema_version,
            "coordinate_reference": deepcopy(coordinate_reference),
            "visibility": deepcopy(document.visibility),
        },
    }
    db.commit()
    db.refresh(estate)
    _record_estate_layout_action(
        db, current_user, "estate_scene_document_imported", "estate", estate.id,
        {"schema_version": document.schema_version, "instance_count": len(document.instances)},
    )
    db.commit()
    return get_estate_tree(estate.id, current_user, db)


@router.get("/{estate_id}/blueprint-diff/{blueprint_id}")
def get_estate_blueprint_diff(estate_id: int, blueprint_id: str, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    blueprint = next((item for item in SITE_BLUEPRINTS.values() if item["id"] == blueprint_id), None)
    if not blueprint:
        raise HTTPException(status_code=404, detail="Site blueprint not found")

    estate_layout = estate.layout or {}
    attached = estate_layout.get("blueprint") or {}
    current_nodes = db.query(EstateNode).filter(EstateNode.estate_id == estate.id).order_by(EstateNode.id).all()

    additions = []
    changes = []
    removals = []
    def canonical_links(node: EstateNode) -> dict:
        metadata = node.node_metadata or {}
        return {
            key: deepcopy(metadata[key])
            for key in (
                "twin_id",
                "canonical_asset_id",
                "canonical_twin_id",
                "device_id",
                "robot_id",
            )
            if key in metadata and metadata[key] not in (None, "")
        }

    for index, node_spec in enumerate(blueprint["nodes"]):
        name = node_spec["name"]
        matching = next((node for node in current_nodes if node.name == name), None)
        snapshot = {
            "name": name,
            "node_type": node_spec["node_type"],
            "position": deepcopy(node_spec["position"]),
            "dimensions": deepcopy(node_spec["dimensions"]),
        }
        if matching is None:
            additions.append(snapshot)
        elif (
            matching.node_type != snapshot["node_type"]
            or matching.position != snapshot["position"]
            or matching.dimensions != snapshot["dimensions"]
        ):
            changes.append({
                "name": name,
                "estate_node_id": matching.id,
                "canonical_links": canonical_links(matching),
                "preservation": "geometry_change_requires_explicit_apply",
                "current": {
                    "node_type": matching.node_type,
                    "position": deepcopy(matching.position or {}),
                    "dimensions": deepcopy(matching.dimensions or {}),
                },
                "published": snapshot,
            })

    published_names = {node_spec["name"] for node_spec in blueprint["nodes"]}
    removals = [
        {
            "estate_node_id": node.id,
            "name": node.name,
            "reason": "not present in published blueprint",
            "canonical_links": canonical_links(node),
            "orphan_risk": bool(canonical_links(node)),
            "preservation": "canonical records and history are preserved; visual instance removal is explicit",
        }
        for node in current_nodes
        if node.name not in published_names
    ]

    return {
        "estate_id": estate.id,
        "blueprint": {"id": blueprint["id"], "version": blueprint["version"], "category": blueprint["category"]},
        "attached_blueprint": deepcopy(attached),
        "instance_version": str(attached.get("version") or "custom"),
        "additions": additions,
        "changes": changes,
        "removals": removals,
        "requires_confirmation": bool(additions or changes or removals),
        "migration_policy": {
            "silent_customer_geometry_rewrite": False,
            "explicit_confirmation_required": True,
            "preserve_custom_nodes": True,
            "preserve_canonical_devices": True,
            "preserve_telemetry_history": True,
            "preserve_audit_records": True,
            "preserve_coordinate_provenance": True,
            "orphaned_visual_instances": "require explicit review and remapping",
        },
    }


@router.post("/{estate_id}/blueprint-apply")
def apply_estate_blueprint(estate_id: int, schema: BlueprintApply, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    if not schema.confirmed:
        raise HTTPException(status_code=422, detail="Blueprint apply requires explicit confirmation")

    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    blueprint = next((item for item in SITE_BLUEPRINTS.values() if item["id"] == schema.blueprint_id), None)
    if not blueprint:
        raise HTTPException(status_code=404, detail="Site blueprint not found")

    attached = deepcopy((estate.layout or {}).get("blueprint") or {})
    if schema.expected_instance_version is not None and str(attached.get("version") or "custom") != schema.expected_instance_version:
        raise HTTPException(status_code=409, detail="Estate blueprint attachment changed since diff was loaded")

    estate.layout = {
        **deepcopy(estate.layout or {}),
        "blueprint": {"id": blueprint["id"], "version": blueprint["version"], "category": blueprint["category"]},
        "blueprint_applied_at": datetime.utcnow().isoformat(),
        "blueprint_applied_from": deepcopy(attached),
    }
    db.flush()
    db.commit()
    db.refresh(estate)
    _record_estate_layout_action(
        db, current_user, "estate_blueprint_applied", "estate", estate.id,
        {"blueprint_id": blueprint["id"], "blueprint_version": blueprint["version"], "applied_from": attached},
    )
    db.commit()
    tree = get_estate_tree(estate.id, current_user, db)
    return {
        **tree,
        "blueprint_applied": {
            "id": blueprint["id"],
            "version": blueprint["version"],
            "applied_from": deepcopy(attached),
            "confirmed": True,
        },
    }


@router.post("/{estate_id}/clone")
def clone_estate(estate_id: int, schema: EstateClone, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    source = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not source:
        raise HTTPException(status_code=404, detail="Estate not found")

    name = (schema.name or f"{source.name} Copy").strip()
    if not name or len(name) > 255:
        raise HTTPException(status_code=422, detail="name must contain 1 to 255 non-whitespace characters")
    description = source.description if schema.description is None else schema.description
    if description is not None and len(description) > 500:
        raise HTTPException(status_code=422, detail="description must be no more than 500 characters")

    clone = Estate(
        tenant_id=tenant_id_for(current_user),
        name=name,
        description=description,
        layout=deepcopy(source.layout or {}),
    )
    db.add(clone)
    db.flush()

    id_map = {}
    for source_node in db.query(EstateNode).filter(EstateNode.estate_id == source.id).order_by(EstateNode.id).all():
        cloned_node = EstateNode(
            estate_id=clone.id,
            parent_id=id_map.get(source_node.parent_id) if source_node.parent_id is not None else None,
            node_type=source_node.node_type,
            name=source_node.name,
            description=source_node.description,
            position=deepcopy(source_node.position or {}),
            dimensions=deepcopy(source_node.dimensions or {}),
            node_metadata=deepcopy(source_node.node_metadata or {}),
        )
        db.add(cloned_node)
        db.flush()
        id_map[source_node.id] = cloned_node.id

    db.flush()
    db.commit()
    db.refresh(clone)
    _record_estate_layout_action(
        db, current_user, "estate_cloned", "estate", clone.id,
        {"source_estate_id": source.id, "name": clone.name, "node_count": len(id_map)},
    )
    db.commit()
    return get_estate_tree(clone.id, current_user, db)


@router.get("/{estate_id}/categories")
def list_estate_categories(estate_id: int, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    layout = estate.layout or {}
    categories = layout.get("custom_categories")
    return {"estate_id": estate.id, "categories": deepcopy(categories if isinstance(categories, list) else [])}


@router.put("/{estate_id}/categories")
def update_estate_categories(estate_id: int, schema: EstateCategoriesUpdate, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")

    categories = []
    seen_ids = set()
    for category in schema.categories:
        category_id = category.id.strip().lower()
        name = category.name.strip()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", category_id):
            raise HTTPException(status_code=422, detail="category id must contain 1 to 64 lowercase letters, numbers, hyphens, or underscores")
        if category_id in seen_ids:
            raise HTTPException(status_code=422, detail="category ids must be unique")
        if not name or len(name) > 255:
            raise HTTPException(status_code=422, detail="category name must contain 1 to 255 non-whitespace characters")

        seen_ids.add(category_id)
        node_types = []
        seen_types = set()
        for node_type in category.node_types:
            normalized_type = str(node_type).strip().lower()
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", normalized_type):
                raise HTTPException(status_code=422, detail="category node_types must contain 1 to 64 lowercase letters, numbers, hyphens, or underscores")
            if normalized_type not in seen_types:
                seen_types.add(normalized_type)
                node_types.append(normalized_type)

        categories.append({
            "id": category_id,
            "name": name,
            "node_types": node_types,
            "metadata": deepcopy(category.metadata),
        })

    estate.layout = {**deepcopy(estate.layout or {}), "custom_categories": categories}
    db.commit()
    db.refresh(estate)
    _record_estate_layout_action(
        db, current_user, "estate_categories_updated", "estate", estate.id,
        {"category_count": len(categories), "category_ids": sorted(seen_ids)},
    )
    db.commit()
    return {"estate_id": estate.id, "categories": categories}


@router.get("/{estate_id}/operational-bindings")
def get_estate_operational_bindings(
    estate_id: int,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    """Resolve visual hierarchy links to tenant-scoped canonical twin records."""
    tenant_id = tenant_id_for(current_user)
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id,
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")

    nodes = db.query(EstateNode).filter(EstateNode.estate_id == estate.id).order_by(EstateNode.id).all()
    devices = db.query(DigitalTwinDevice).filter(DigitalTwinDevice.tenant_id == tenant_id).all()
    devices_by_id = {str(device.id): device for device in devices}
    devices_by_device_id = {str(device.device_id): device for device in devices}
    now = datetime.utcnow()
    bindings = []

    for node in nodes:
        metadata = node.node_metadata or {}
        canonical_id = (
            metadata.get("canonical_twin_id")
            or metadata.get("twin_id")
            or metadata.get("robot_id")
            or metadata.get("device_id")
        )
        if canonical_id in (None, ""):
            continue
        canonical_id = str(canonical_id)
        device = devices_by_id.get(canonical_id) or devices_by_device_id.get(canonical_id)
        if device is None:
            bindings.append({
                "estate_node_id": node.id,
                "canonical_twin_id": canonical_id,
                "state": "unavailable",
                "source": "unknown",
                "freshness": "unknown",
                "last_updated": None,
                "connectivity": "unknown",
                "verification": "unverified",
                "simulation_enabled": None,
                "commissioned": False,
                "operation": "scene-only",
            })
            continue

        adapter = str(device.adapter_type or "unknown").lower()
        if adapter == "simulation" or bool(device.simulation_enabled):
            source = "simulation"
        elif adapter in {"serial", "mqtt", "grpc", "rest", "local_iot"}:
            source = "physical-adapter" if bool(device.commissioned) else "configured-adapter"
        else:
            source = "unknown"

        last_updated = device.last_updated
        if last_updated is None:
            freshness = "unknown"
            stale = True
        else:
            age_seconds = max(0.0, (now - last_updated).total_seconds())
            stale = age_seconds >= 300
            freshness = "stale" if stale else "fresh"

        status = str(device.status or "unknown").lower()
        connectivity = "offline" if status in {"offline", "error", "disconnected"} else (
            "online" if status in {"online", "active", "idle", "moving", "charging", "normal", "secure"} else "unknown"
        )
        verification = "physically-verified" if (
            bool(device.commissioned)
            and adapter != "simulation"
            and connectivity == "online"
        ) else ("configured" if bool(device.commissioned) else "unverified")

        bindings.append({
            "estate_node_id": node.id,
            "canonical_twin_id": canonical_id,
            "device_id": device.device_id,
            "device_kind": device.kind,
            "device_type": device.device_type,
            "state": "bound",
            "source": source,
            "freshness": freshness,
            "last_updated": last_updated.isoformat() if last_updated else None,
            "connectivity": connectivity,
            "verification": verification,
            "simulation_enabled": bool(device.simulation_enabled),
            "commissioned": bool(device.commissioned),
            "operation": "scene-and-twin-spatial-sync",
            "status": device.status,
            "position": deepcopy(device.position or {}),
            "orientation": deepcopy(device.orientation or {}),
        })

    return {
        "estate_id": estate.id,
        "bindings": bindings,
        "policy": {
            "scene_edits_send_commands": False,
            "scene_edits_alter_canonical_devices": True,
            "scene_edits_update_spatial_fields_only": True,
            "linked_spatial_edits_require": ["zones.manage", "devices.manage"],
            "physical_control_requires": [
                "devices.control permission",
                "commissioning",
                "interlock-clear state",
                "command confirmation where required",
                "audit record",
            ],
        },
    }


@router.get("/{estate_id}/authoring-draft")
def get_estate_authoring_draft(estate_id: int, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    layout = estate.layout or {}
    return {
        "estate_id": estate.id,
        "draft": deepcopy(layout.get("authoring_draft") or {}),
        "version": int(layout.get("authoring_version") or 0),
        "updated_at": layout.get("authoring_updated_at"),
        "history": deepcopy(layout.get("authoring_history") or []),
    }


@router.put("/{estate_id}/authoring-draft")
def save_estate_authoring_draft(
    estate_id: int,
    schema: AuthoringDraftSave,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    layout = deepcopy(estate.layout or {})
    current_version = int(layout.get("authoring_version") or 0)
    if schema.expected_version is not None and schema.expected_version != current_version:
        raise HTTPException(status_code=409, detail="Authoring draft changed since it was loaded")
    if not isinstance(schema.draft, dict):
        raise HTTPException(status_code=422, detail="draft must be an object")

    previous_draft = deepcopy(layout.get("authoring_draft") or {})
    history = deepcopy(layout.get("authoring_history") or [])
    if previous_draft:
        history.append({
            "version": current_version,
            "draft": previous_draft,
            "saved_at": layout.get("authoring_updated_at"),
        })
        history = history[-20:]
    new_version = current_version + 1
    now = datetime.utcnow().isoformat()
    estate.layout = {
        **layout,
        "authoring_draft": deepcopy(schema.draft),
        "authoring_version": new_version,
        "authoring_updated_at": now,
        "authoring_history": history,
    }
    db.commit()
    db.refresh(estate)
    _record_estate_layout_action(
        db, current_user, "estate_authoring_draft_saved", "estate", estate.id,
        {"authoring_version": new_version},
    )
    db.commit()
    return {
        "estate_id": estate.id,
        "draft": deepcopy(schema.draft),
        "version": new_version,
        "updated_at": now,
        "history": history,
    }


@router.post("/{estate_id}/authoring-draft/discard")
def discard_estate_authoring_draft(
    estate_id: int,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    estate = db.query(Estate).filter(
        Estate.id == estate_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    layout = deepcopy(estate.layout or {})
    layout.pop("authoring_draft", None)
    estate.layout = layout
    db.commit()
    db.refresh(estate)
    _record_estate_layout_action(
        db, current_user, "estate_authoring_draft_discarded", "estate", estate.id,
        {"discarded": True},
    )
    db.commit()
    return {"estate_id": estate.id, "draft": {}, "version": int(layout.get("authoring_version") or 0), "discarded": True}


@router.get("/{estate_id}/tree")
def get_estate_tree(estate_id: int, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    estate = db.query(Estate).filter(Estate.id == estate_id, Estate.tenant_id == tenant_id_for(current_user)).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    nodes = db.query(EstateNode).filter(EstateNode.estate_id == estate.id).order_by(EstateNode.id).all()
    return {"estate": estate_dict(estate), "nodes": [node_dict(node) for node in nodes]}


@router.post("/{estate_id}/nodes")
def create_estate_node(estate_id: int, schema: NodeCreate, current_user=Depends(get_current_user), db=Depends(get_db)) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    estate = db.query(Estate).filter(Estate.id == estate_id, Estate.tenant_id == tenant_id_for(current_user)).first()
    if not estate:
        raise HTTPException(status_code=404, detail="Estate not found")
    _validate_node_parent(db, estate.id, schema.node_type, schema.parent_id)
    _validate_node_vector(schema.position, "position")
    _validate_node_vector(schema.dimensions, "dimensions", positive=True)
    metadata = deepcopy(schema.metadata)
    if "provenance" in metadata:
        metadata["provenance"] = _validate_spatial_provenance(metadata["provenance"])
    name = schema.name.strip()
    if not name or len(name) > 255:
        raise HTTPException(status_code=422, detail="name must contain 1 to 255 non-whitespace characters")
    node = EstateNode(
        estate_id=estate.id,
        node_type=schema.node_type.strip().lower(),
        name=name,
        parent_id=schema.parent_id,
        description=schema.description,
        position=schema.position,
        dimensions=schema.dimensions,
        node_metadata=metadata,
    )
    db.add(node)
    db.flush()
    _record_estate_layout_action(
        db, current_user, "estate_node_created", "estate_node", node.id,
        {"estate_id": estate.id, "parent_id": node.parent_id, "node_type": node.node_type,
         "name": node.name, "position": node.position or {}, "dimensions": node.dimensions or {}},
    )
    db.refresh(node)
    return node_dict(node)


@router.put("/nodes/{node_id}")
def update_estate_node(
    node_id: int,
    schema: NodeUpdate,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
    background_tasks: BackgroundTasks = None,
) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    node = db.query(EstateNode).join(Estate, Estate.id == EstateNode.estate_id).filter(
        EstateNode.id == node_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not node:
        raise HTTPException(status_code=404, detail="Site hierarchy node not found")

    expected_updated_at = schema.expected_updated_at
    current_updated_at = node.updated_at
    if expected_updated_at is not None and current_updated_at is not None:
        expected_updated_at = expected_updated_at.replace(tzinfo=None)
        if expected_updated_at != current_updated_at:
            raise HTTPException(status_code=409, detail="Site hierarchy node changed since it was loaded")

    changes = schema.model_dump(
        exclude_unset=True,
        exclude={"expected_updated_at", "expected_canonical_twin_updated_at"},
    )
    spatial_change_requested = "position" in changes or "orientation" in changes
    next_parent_id = node.parent_id
    if "parent_id" in schema.model_fields_set:
        next_parent_id = schema.parent_id
    _validate_node_parent(db, node.estate_id, node.node_type, next_parent_id, node.id)

    if "node_type" in changes:
        node_type = str(changes["node_type"] or "").strip().lower()
        _validate_node_parent(db, node.estate_id, node_type, next_parent_id, node.id)
        changes["node_type"] = node_type
    if "name" in changes:
        name = changes["name"].strip()
        if not name or len(name) > 255:
            raise HTTPException(status_code=422, detail="name must contain 1 to 255 non-whitespace characters")
        changes["name"] = name
    if "description" in changes and changes["description"] is not None and len(changes["description"]) > 500:
        raise HTTPException(status_code=422, detail="description must be no more than 500 characters")
    if "position" in changes:
        _validate_node_vector(changes["position"], "position")
    if "dimensions" in changes:
        _validate_node_vector(changes["dimensions"], "dimensions", positive=True)
    if "orientation" in changes:
        _validate_node_vector(changes["orientation"], "orientation")
        if any(abs(axis) > 36_000 for axis in changes["orientation"].values()):
            raise HTTPException(status_code=422, detail="orientation values must be within +/- 36,000 degrees")
    if "provenance" in changes:
        changes["provenance"] = _validate_spatial_provenance(changes["provenance"])
    if "spatial_status" in changes and changes["spatial_status"] not in {"inferred", "surveyed", "imported"}:
        raise HTTPException(status_code=422, detail="spatial_status must be inferred, surveyed, or imported")
    if "coordinate_system" in changes and changes["coordinate_system"] is not None and not changes["coordinate_system"].strip():
        raise HTTPException(status_code=422, detail="coordinate_system cannot be blank")
    if "length_unit" in changes and changes["length_unit"] is not None and not changes["length_unit"].strip():
        raise HTTPException(status_code=422, detail="length_unit cannot be blank")
    if "metadata" in changes:
        supplied_metadata = changes.pop("metadata")
        if supplied_metadata is not None:
            for key in ("hidden", "locked"):
                if key in supplied_metadata and not isinstance(supplied_metadata[key], bool):
                    raise HTTPException(status_code=422, detail=f"{key} metadata must be a boolean")
            metadata = dict(node.node_metadata or {})
            metadata.update(deepcopy(supplied_metadata))
            node.node_metadata = metadata

    metadata = dict(node.node_metadata or {})
    for field in ("orientation", "spatial_status", "coordinate_system", "length_unit", "provenance"):
        if field in changes:
            value = changes.pop(field)
            if value is None:
                metadata.pop(field, None)
            else:
                metadata[field] = value

    canonical_twin_id = (
        metadata.get("canonical_twin_id")
        or metadata.get("twin_id")
        or metadata.get("robot_id")
        or metadata.get("device_id")
    )
    canonical_device = None
    canonical_twin_revision = None
    if canonical_twin_id not in (None, "") and spatial_change_requested:
        if not has_permission(current_user, "devices.manage"):
            raise HTTPException(status_code=403, detail="Linked twin spatial edits require device-management permission")
        if schema.expected_updated_at is None or schema.expected_canonical_twin_updated_at is None:
            raise HTTPException(
                status_code=409,
                detail="Refresh the linked node and canonical twin before changing their shared position.",
            )
        canonical_twin_id = str(canonical_twin_id)
        device_query = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.tenant_id == tenant_id_for(current_user),
        )
        canonical_device = device_query.filter(
            DigitalTwinDevice.device_id == canonical_twin_id,
        ).first()
        if canonical_device is None and canonical_twin_id.isdecimal():
            canonical_device = device_query.filter(
                DigitalTwinDevice.id == int(canonical_twin_id),
            ).first()
        if canonical_device is None:
            raise HTTPException(status_code=409, detail="Linked canonical twin is unavailable; refresh the site bindings.")

        expected_twin_updated_at = schema.expected_canonical_twin_updated_at.replace(tzinfo=None)
        if canonical_device.last_updated is None or canonical_device.last_updated != expected_twin_updated_at:
            raise HTTPException(
                status_code=409,
                detail="Canonical twin changed since it was loaded. Refresh the site bindings before saving.",
            )

        node_coordinate_system = str(metadata.get("coordinate_system") or "site-local")
        node_length_unit = str(metadata.get("length_unit") or "m")
        if canonical_device.coordinate_system and canonical_device.coordinate_system != node_coordinate_system:
            raise HTTPException(
                status_code=409,
                detail="Linked node and canonical twin use different coordinate systems; resolve the reference before syncing.",
            )
        if canonical_device.length_unit and canonical_device.length_unit != node_length_unit:
            raise HTTPException(
                status_code=409,
                detail="Linked node and canonical twin use different length units; resolve the units before syncing.",
            )

        if spatial_change_requested and "spatial_status" not in changes:
            metadata["spatial_status"] = "inferred"
        node_position = deepcopy(changes.get("position", node.position) or {})
        node_orientation = deepcopy(metadata.get("orientation") or {})
        twin_spatial_status = "surveyed" if metadata.get("spatial_status") == "surveyed" else "inferred"
        canonical_twin_revision = _next_spatial_revision(canonical_device.last_updated)
        twin_update_count = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.id == canonical_device.id,
            DigitalTwinDevice.tenant_id == tenant_id_for(current_user),
            DigitalTwinDevice.last_updated == canonical_device.last_updated,
        ).update({
            "position": node_position,
            "position_configured": True,
            "orientation": node_orientation,
            "spatial_status": twin_spatial_status,
            "coordinate_system": node_coordinate_system,
            "length_unit": node_length_unit,
            "last_updated": canonical_twin_revision,
        }, synchronize_session=False)
        if twin_update_count != 1:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Canonical twin changed while saving. Refresh the site bindings before trying again.",
            )

    node_update_values = {
        "parent_id": next_parent_id,
        "node_metadata": metadata,
        **changes,
    }
    if "parent_id" in node_update_values:
        node_update_values["parent_id"] = next_parent_id
    if schema.expected_updated_at is not None:
        node_revision = _next_spatial_revision(current_updated_at)
        node_update_values["updated_at"] = node_revision
        node_update_count = db.query(EstateNode).filter(
            EstateNode.id == node.id,
            EstateNode.updated_at == current_updated_at,
        ).update(node_update_values, synchronize_session=False)
        if node_update_count != 1:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Site hierarchy node changed while saving. Refresh the scene before trying again.",
            )
    else:
        node.parent_id = next_parent_id
        node.node_metadata = metadata
        for field, value in changes.items():
            setattr(node, field, value)

    db.flush()
    db.commit()
    db.refresh(node)
    if canonical_device is not None:
        db.refresh(canonical_device)
    _record_estate_layout_action(
        db, current_user, "estate_node_updated", "estate_node", node.id,
        {"estate_id": node.estate_id, "parent_id": node.parent_id, "node_type": node.node_type,
         "name": node.name, "position": node.position or {}, "dimensions": node.dimensions or {},
         "canonical_twin_id": canonical_twin_id if canonical_device is not None else None,
         "canonical_twin_spatial_revision": canonical_twin_revision.isoformat() if canonical_twin_revision else None},
    )
    if canonical_device is not None:
        _record_estate_layout_action(
            db, current_user, "canonical_twin_spatial_updated_from_scene", "digital_twin_device",
            canonical_device.id,
            {
                "estate_id": node.estate_id,
                "estate_node_id": node.id,
                "canonical_twin_id": canonical_device.device_id,
                "position": canonical_device.position or {},
                "orientation": canonical_device.orientation or {},
                "spatial_status": canonical_device.spatial_status,
                "coordinate_system": canonical_device.coordinate_system,
                "length_unit": canonical_device.length_unit,
                "device_command_sent": False,
            },
        )
    db.refresh(node)
    db.commit()
    if canonical_device is not None and background_tasks is not None:
        from backend.routers.digital_twin import _snapshot
        from backend import realtime

        background_tasks.add_task(
            realtime.emit_tenant_event,
            "digital_twin:device_update",
            _snapshot(canonical_device),
            tenant_id_for(current_user),
        )
    return node_dict(node)


@router.delete("/nodes/{node_id}")
def delete_estate_node(
    node_id: int,
    current_user=Depends(get_current_user),
    db=Depends(get_db),
) -> dict:
    if not has_permission(current_user, "zones.manage"):
        raise HTTPException(status_code=403, detail="Missing required zone-management permission")
    node = db.query(EstateNode).join(Estate, Estate.id == EstateNode.estate_id).filter(
        EstateNode.id == node_id,
        Estate.tenant_id == tenant_id_for(current_user),
    ).first()
    if not node:
        raise HTTPException(status_code=404, detail="Site hierarchy node not found")
    if db.query(EstateNode.id).filter(EstateNode.parent_id == node.id).first():
        raise HTTPException(status_code=409, detail="Move or delete child nodes before deleting this node")
    details = {"estate_id": node.estate_id, "parent_id": node.parent_id, "node_type": node.node_type, "name": node.name}
    _record_estate_layout_action(db, current_user, "estate_node_deleted", "estate_node", node.id, details)
    db.delete(node)
    db.commit()
    return {"deleted": True, "id": node_id}