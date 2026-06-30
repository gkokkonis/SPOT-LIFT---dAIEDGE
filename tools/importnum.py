import os
import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path


def load_depth_matrix(parent_path: Path) -> np.ndarray:

    file_path = parent_path / "point_clouds" / "isaac_depth_matrix.npy"
    return np.load(file_path)


def analyze_depth(depth_matrix: np.ndarray) -> tuple:

    valid_depths = np.where(depth_matrix > 0, depth_matrix, np.inf)
    min_dist = np.min(valid_depths)
    y_min, x_min = np.unravel_index(np.argmin(valid_depths), valid_depths.shape)
    return min_dist, x_min, y_min


def save_visualization(depth_matrix: np.ndarray, x_min: int, y_min: int, output_path: str):

    plt.figure(figsize=(10, 6))
    plt.imshow(np.clip(depth_matrix, 0, 5.0), cmap="jet")
    plt.colorbar(label="Distance (meters)")
    plt.title("Isaac Sim - Depth Map Feedback")
    plt.scatter(x_min, y_min, color="red", marker="x", s=150, linewidths=3, label="Closest Object")
    plt.legend()
    plt.savefig(output_path, bbox_inches="tight", dpi=300)
    plt.close()


def main():
    
    parent_path = Path(__file__).parent.resolve()

    # Load
    print("Loading depth matrix...")
    depth_matrix = load_depth_matrix(parent_path)
    print(f"Shape: {depth_matrix.shape}\n")

    # Analyze
    min_dist, x_min, y_min = analyze_depth(depth_matrix)
    print(f"Closest object detected at: {min_dist:.2f} meters")
    print(f"Location — Row: {y_min}, Column: {x_min}\n")

    # Visualize
    output_path = parent_path / "cloud_visualization" / "depth_map_result.png"
    print("Generating and saving visualization...")
    save_visualization(depth_matrix, x_min, y_min, str(output_path))
    print(f"Saved to: {output_path}")


if __name__ == "__main__":
    main()