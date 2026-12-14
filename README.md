# Lung Density Segmentation app

this is a test

Windows desktop app for doctors. It finds the CT series in patients' DICOM
folders, segments the lungs (lungmask R231), sorts lung voxels into five density
classes with the fitted GMM, smooths the labels (the "averaged" segmentation),
and computes radiomics. Doctors review the result slice by slice, in 3D, and in
tables. **For research use only.**

The method is the one in `my-original-code/Automated.py` (on CPU); only the
averaged segmentation is kept. `tools/compare_with_original.py` checks that
the numbers match.

| Label | Class                |
|-------|----------------------|
| 1     | Air                  |
| 2     | Healthy lungs        |
| 3     | Ground glass opacity |
| 4     | Consolidation        |
| 5     | Other dense tissue   |

## Using the app

1. **Add Patients…** — pick a folder; the app lists the patient folders in it
   with checkboxes. You can also drop patient folders onto the window. Scouts,
   dose reports and very short series are skipped. New series appear under
   **To process**.
2. **Results Folder…** — where results are saved. The app remembers it and
   lists everything in it under **Results** every time it starts.
3. **Run** — processes everything under *To process*, with the time left in the
   status bar. **Cancel** stops at once; the series in progress is discarded.
4. Click a series under *Results* to review it:
   - **Slices**: wheel = slice, Ctrl + wheel = zoom, drag = pan, `M` = show/hide.
   - **3D**: built when you open the tab. Tick classes on or off.
   - **Volumes**: a bar of the class shares for the selected series, and a table
     of mL and % of lung for every series.
   - **Radiomics**: the full feature table. **Download CSV…** saves what is shown.
5. Tidy up: select series (or a whole patient) under *Results* and press
   **Clear from List** (or Delete key). This only hides them in the app; their
   files stay in the results folder. **Show cleared** brings them back into view.
   Under *To process*, **Remove** only takes them off the list. Right-click for
   more: show in Explorer, process again, put back in the list, and
   **Delete files…** (moves the results to the Recycle Bin, after a confirmation).
6. Layout: drag the divider between the lists and the viewer; double-click it
   to hide or show the lists. Right-click a list header to show the Slices
   column. The layout resets to the default each time the app starts.

A series marked **⚠ Check** finished, but the lung-mask checks found something
unusual (for example, only one lung). Hover over it for details. The search box
filters both lists.

## Results on disk

The results folder copies the input folder names:

```
<results folder>/
  all_summary.csv            volumes of every series (updated automatically)
  all_radiomics.csv          radiomics of every series (updated automatically)
  series_manifest.csv        every series, status, processing time
  Patient001/PAT00001/STD00001/SER00001/
      CT.nii.gz
      lung_mask.nii.gz
      segmentation.nii.gz    density classes 1-5
      summary.csv            voxels, mL and % of lung per class
      radiomics.csv          one row per class
      details/               series_metadata.json, settings.json, qc.json,
                             timings.json, processing.log
```

If two CT series share one input folder, each gets a `Series_<number>`
subfolder. A series is written to a `….partial` folder first and renamed only
when every step succeeded. If `all_*.csv` is open in Excel it cannot be updated;
close it and it updates after the next series.

## Setting up the build PC (once)

Double-click `setup_windows.bat`. It shows what it will install and asks
first, then installs uv, Git, Microsoft C++ Build Tools (Windows asks for admin
permission) and Inno Setup with winget, Python 3.12 and all packages, the
lungmask weights, checks the GMM against the original model, and can add a
desktop shortcut. It is safe to run again; its output is saved in `setup.log`.

Then start the app with `run_windows.bat` (or the shortcut).

## Testing on another PC before building

1. On the build PC, double-click `make_test_package.bat`. The first time it
   compiles PyRadiomics once into `wheels\` (`tools\build_pyradiomics_wheel.bat`).
   Result: `dist\SegApp-test.zip` (code, models, no patient data).
2. On the test PC: unzip, open the `SegApp` folder, double-click
   **`test_run.bat`**. The first run installs uv (if needed), Python 3.12 and
   the packages into `.venv-test` — no compiler, no Git, no admin rights.
3. Choose **1** to start the app, or **2** for a speed test on one patient; send
   back the `speed_test_result.txt` it writes.

## Building the app for doctors

Double-click `build_windows.bat`. With Inno Setup installed it makes
**`dist\LungDensitySeg-Setup-<version>.exe`**: it installs for the current
user without admin rights and adds desktop and Start-menu shortcuts with the
app's logo, plus an uninstaller. Without Inno Setup it makes
`dist\LungDensitySeg-windows.zip` instead.

The installer is not code-signed, so Windows may show "Windows protected your
PC" → *More info* → *Run anyway*.

## When something goes wrong

The app keeps its own logs in `%LOCALAPPDATA%\LungDensitySeg\`:

- `app.log` — every start and normal exit, and Python errors with details. A
  line "the previous session ended unexpectedly" means the app closed by itself.
- `app_crash.log`, `worker_crash.log` — hard crashes Python cannot catch
  (for example, a graphics-driver crash).
- `graphics.json` — result of the 3D graphics test. On a PC whose graphics
  chip fails the test, the 3D view is drawn by the CPU ("compatible 3D mode").
  Delete this file to test again.

Each series also has `details\processing.log` and `details\timings.json`.

## Checking that results match the original script

1. `uv run --with scikit-learn --with joblib python tools/check_gmm.py my-original-code\GMM_parameters_COVID-19.joblib`
   should print `RESULT: IDENTICAL`.
2. Process the same patients with the app and with `Automated.py` (on CPU), then
   `uv run python tools/compare_with_original.py "<app results folder>" "<original results folder>"`.
   Series are matched by their DICOM series UID.

lungmask on an NVIDIA GPU (TF32) can give a different lung mask from the CPU;
the app always uses the CPU.

## Test data

`uv run python tools/make_sample_dicom.py sample_data --cases 2` writes
synthetic CT series (not anatomy) in the same layout as a CD export.

## Code layout

```
main.py                    entry point (logs, crash recorder)
segapp/engine/             processing, no GUI code
  discovery.py             finding CT series; results folder names
  pipeline.py              lungmask, GMM, median filter, radiomics, timings
  gmm.py                   the GMM prediction in NumPy
  worker.py                the worker process (model loaded once per batch)
  results.py               results layout, combined tables
  settings.py              analysis settings and class names
segapp/gui/                window, lists, viewers, tables, dialogs, icons
models/                    GMM numbers and lungmask weights
assets/                    logo (logo.svg → logo.ico)
tools/                     checks, speed test, test data, model download, icon
my-original-code/          your original script (kept on your PC only, not in Git)
```
