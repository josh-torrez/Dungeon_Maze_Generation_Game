#!/usr/bin/env python3
"""
Test script to load and inspect FBX assets
"""
import os
from obj_loader import load_model

def test_load_fbx():
    """Load and inspect the dungeon FBX file"""
    fbx_path = "Assets/low poly dungeon assets.fbx"

    if not os.path.exists(fbx_path):
        print(f"Error: File not found: {fbx_path}")
        return

    print(f"Loading: {fbx_path}")
    print("=" * 60)

    try:
        model = load_model(fbx_path)

        print(f"✓ Successfully loaded FBX file!")
        print(f"\nDebug Info:")
        print(f"  Scene object: {model.scene}")
        print(f"  Has meshes attr: {hasattr(model.scene, 'meshes')}")
        print(f"  Has materials attr: {hasattr(model.scene, 'materials')}")
        if hasattr(model.scene, 'meshes'):
            print(f"  Raw scene meshes count: {len(model.scene.meshes) if model.scene.meshes else 0}")
        if hasattr(model.scene, 'materials'):
            print(f"  Raw scene materials count: {len(model.scene.materials) if model.scene.materials else 0}")

        print(f"\nModel Statistics:")
        print(f"  Total meshes: {len(model.meshes)}")
        print(f"  Total materials: {len(model.materials)}")

        print(f"\n{'='*60}")
        print("Materials:")
        print(f"{'='*60}")
        for i, mat in enumerate(model.materials):
            print(f"\n[{i}] {mat.name}")
            print(f"    Diffuse:  {mat.diffuse}")
            print(f"    Ambient:  {mat.ambient}")
            print(f"    Specular: {mat.specular}")
            print(f"    Shininess: {mat.shininess}")
            if mat.texture_path:
                print(f"    Texture: {mat.texture_path}")

        print(f"\n{'='*60}")
        print("Meshes:")
        print(f"{'='*60}")
        for i, mesh in enumerate(model.meshes):
            print(f"\n[{i}] {mesh.name}")
            print(f"    Vertices:  {len(mesh.vertices)}")
            print(f"    Normals:   {len(mesh.normals)}")
            print(f"    TexCoords: {len(mesh.texcoords)}")
            print(f"    Indices:   {len(mesh.indices)}")
            print(f"    Triangles: {len(mesh.indices) // 3}")
            if mesh.material_index is not None:
                mat_name = model.materials[mesh.material_index].name if mesh.material_index < len(model.materials) else "Unknown"
                print(f"    Material:  [{mesh.material_index}] {mat_name}")

        print(f"\n{'='*60}")
        print("Summary:")
        print(f"{'='*60}")
        total_verts = sum(len(m.vertices) for m in model.meshes)
        total_tris = sum(len(m.indices) // 3 for m in model.meshes)
        print(f"  Total vertices: {total_verts:,}")
        print(f"  Total triangles: {total_tris:,}")
        print(f"\n✓ FBX loader is working correctly!")

    except Exception as e:
        print(f"✗ Error loading FBX: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_load_fbx()
