"""Does the GPU change the lungmask result? Runs lungmask three ways on one CT.

Run it on the GPU machine, with the Python you use for Automated.py:

    python gpu_vs_cpu_lungmask.py "<path to CT_volume.nii.gz>"

1. GPU, default settings (TF32 on), as Automated.py runs there
2. GPU with TF32 off (full float32 precision)
3. CPU (what the app does)
"""

import sys
import time
import warnings

warnings.filterwarnings("ignore")


def run(ct_img, force_cpu, tf32):
    import numpy as np
    import torch
    from lungmask.mask import LMInferer

    torch.backends.cudnn.allow_tf32 = tf32
    torch.backends.cuda.matmul.allow_tf32 = tf32
    start = time.time()
    inferer = LMInferer(force_cpu=force_cpu, tqdm_disable=True)
    mask = np.asarray(inferer.apply(ct_img), dtype=np.uint8)
    return mask, time.time() - start


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    import numpy as np
    import SimpleITK as sitk
    import torch

    ct_img = sitk.ReadImage(sys.argv[1])
    voxel_ml = float(np.prod(ct_img.GetSpacing())) / 1000.0
    runs = []
    if torch.cuda.is_available():
        runs += [("GPU, TF32 on (default)", False, True), ("GPU, TF32 off", False, False)]
    else:
        print("No GPU found; only the CPU run is possible here.")
    runs.append(("CPU", True, False))

    results = {}
    for name, force_cpu, tf32 in runs:
        mask, seconds = run(ct_img, force_cpu, tf32)
        results[name] = mask > 0
        lung = int(np.count_nonzero(mask))
        print(f"{name:24s} lung voxels {lung:>10,d}  ({lung * voxel_ml:7.1f} mL)  {seconds:5.1f} s", flush=True)

    cpu = results["CPU"]
    for name, mask in results.items():
        if name != "CPU":
            print(f"{name:24s} differs from CPU in {int(np.count_nonzero(mask != cpu)):,d} voxels")


if __name__ == "__main__":
    main()
