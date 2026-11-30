"""Slice the case for the school's Bambu Lab printers: stl/*.stl -> print/*.gcode.3mf

    python3 slice.py            the coupon, the lid, the tub, and the whole case on one plate
    python3 slice.py coupon     just one
    python3 slice.py case       the lid and the tub together on one plate, to print in one go
    python3 slice.py --printer x2d lid tub     the same for the X2D: print/lid-x2d.gcode.3mf ...

Uses Bambu Studio's own presets for the printer (0.4 nozzle, 0.20mm Standard, Bambu PLA Basic) on
the Textured PEI plate, with 3 walls, 20% infill and a brim. The X1 Carbon is the default. Needs Bambu Studio in /Applications.
The files open in Bambu Studio or Bambu Handy and print as they are; no supports.
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import zipfile

APP = pathlib.Path('/Applications/BambuStudio.app')
PRESETS = APP / 'Contents/Resources/profiles/BBL'
HERE = pathlib.Path(__file__).resolve().parent
# printer, process and filament presets, the model ID Bambu's printers know themselves by, and a
# suffix for the file names
PRINTERS = {
    'x1c': ('Bambu Lab X1 Carbon 0.4 nozzle', '0.20mm Standard @BBL X1C', 'Bambu PLA Basic @BBL X1C', 'BL-P001', ''),
    'x2d': ('Bambu Lab X2D 0.4 nozzle', '0.20mm Standard @BBL X2D', 'Bambu PLA Basic @BBL X2D 0.4 nozzle', 'N6', '-x2d'),
}
CHANGES = {'wall_loops': '3', 'sparse_infill_density': '20%', 'curr_bed_type': 'Textured PEI Plate',
           'brim_type': 'outer_only', 'brim_width': '5'}   # a brim holds the long box's corners down


def preset(kind, name):
    """A system preset with its 'inherits' chain filled in: the command line wants complete settings."""
    data = json.loads((PRESETS / kind / f'{name}.json').read_text())
    parent = data.pop('inherits', None)
    full = preset(kind, parent) if parent else {}
    full.update(data)
    full['from'] = 'system'
    full.pop('instantiation', None)
    return full


def set_model_id(path, model_id):
    """The command line leaves the printer's model ID blank in the plate info; the GUI fills it in."""
    with zipfile.ZipFile(path) as z:
        files = {i: z.read(i.filename) for i in z.infolist()}
    with zipfile.ZipFile(path, 'w') as z:
        for info, data in files.items():
            if info.filename == 'Metadata/slice_info.config':
                data = data.replace(b'key="printer_model_id" value=""', f'key="printer_model_id" value="{model_id}"'.encode())
            z.writestr(info, data)


def slice_part(part, settings, model_id, suffix):
    out = HERE / 'print' / f'{part}{suffix}.gcode.3mf'
    out.parent.mkdir(exist_ok=True)
    out.unlink(missing_ok=True)
    result = subprocess.run([
        str(APP / 'Contents/MacOS/BambuStudio'), '--orient', '0', '--arrange', '1',
        '--load-settings', f"{settings / 'machine.json'};{settings / 'process.json'}",
        '--load-filaments', str(settings / 'filament.json'),
        '--slice', '0', '--outputdir', str(out.parent), '--export-3mf', out.name,
        str(HERE / 'stl' / f'{part}.stl')], capture_output=True, text=True, cwd=out.parent)
    if result.returncode or not out.exists():
        sys.exit(f'{part}: Bambu Studio failed (exit {result.returncode})\n{result.stdout[-1500:]}{result.stderr[-1500:]}')
    for folder in (out.parent, HERE, pathlib.Path.cwd()):          # Bambu Studio's working files
        for leftover in ('plate_1.gcode', 'result.json'):
            (folder / leftover).unlink(missing_ok=True)
    set_model_id(out, model_id)
    with zipfile.ZipFile(out) as z:
        head = z.read('Metadata/plate_1.gcode')[:4000].decode(errors='replace')
    when = next((l.split('total estimated time:')[1].strip() for l in head.splitlines() if 'total estimated time' in l), '?')
    grams = next((l.split(':')[1].strip() for l in head.splitlines() if 'total filament weight' in l), '?')
    print(f'{out.relative_to(HERE)}: {when}, {grams} g of PLA')


if __name__ == '__main__':
    args = sys.argv[1:]
    which = 'x1c'
    if args[:1] == ['--printer']:
        which, args = args[1], args[2:]
    machine_name, process_name, filament_name, model_id, suffix = PRINTERS[which]
    parts = args or ['coupon', 'lid', 'tub', 'case']
    printer, process, filament = preset('machine', machine_name), preset('process', process_name), preset('filament', filament_name)
    process.update(CHANGES)
    with tempfile.TemporaryDirectory() as tmp:
        settings = pathlib.Path(tmp)
        for name, data in [('machine', printer), ('process', process), ('filament', filament)]:
            (settings / f'{name}.json').write_text(json.dumps(data))
        for part in parts:
            slice_part(part, settings, model_id, suffix)
