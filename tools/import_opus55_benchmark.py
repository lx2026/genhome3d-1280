#!/usr/bin/env python3
"""Add the Claude Opus 5.5 reference run to the model comparisons.

The run rebuilt the first two catalog objects of every category (128 objects,
IDs ending -0001 and -0002) from their reference pictures and declared
dimensions. Each object already has a published comparison; this script adds a
``claude-opus-5-5`` entry to it and changes nothing else. Existing entries,
comparison metadata, catalog files and checksums are verified unchanged.

Inputs come from the run folder (``objects/<category>/<slug>/``): ``brief.json``,
``out/meta.json`` (the build record), ``out/validation.json``, ``out/model.usdz``, ``out/hero.jpg``
and ``out/inspect.jpg``, plus ``review/*.json`` for the run report. Packages are
copied byte for byte; renders are resized to the site's 900 px JPEG copies.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil

from PIL import Image

REPOSITORY = 'lx2026/genhome3d-1280'
RUN = 'claude-opus-5-5-2026-12-13'
MODEL = 'Claude Opus 5.5'
ENTRY = 'claude-opus-5-5'
BUILT_ON = '2026-12-13'
ID_OFFSET = 5000  # Opus 5 used 1000+, Fable 5 2000+, Astra 3000+.
PROTECTED = ['catalog.json', 'catalog.csv', 'checksums.sha256',
             'reports/publication-audit.json', 'reports/bench-visual-qc.md']
METHOD = ('Built on its own from the picture and declared dimensions, one agent per '
          'object, using a shared Blender kit and its own code for the object. A '
          'second agent then compared the build with the picture and corrected it.')
SECOND_ROUND = ' A third agent made further corrections to this object.'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def value_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False).encode()).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.candidate')
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    temp.replace(path)


def web_image(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as im:
        im = im.convert('RGB')
        width = min(900, im.width)
        im = im.resize((width, round(im.height * width / im.width)), Image.Resampling.LANCZOS)
        temp = destination.with_name(destination.name + '.candidate')
        im.save(temp, format='JPEG', quality=85, subsampling=0, optimize=True, progressive=True)
        temp.replace(destination)


def copy_package(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(destination.name + '.candidate')
    shutil.copy2(source, temp)
    temp.replace(destination)


def public_run(facts, objects):
    return {
        'run_id': RUN, 'model': MODEL, 'model_id': 'claude-opus-5-5', 'harness': 'Claude Code',
        'asset_count': len(objects), 'category_count': len({o['category_path'] for o in objects}),
        'selection': 'The first two catalog objects of each of the 64 categories (IDs ending -0001 and -0002).',
        'hardware': 'NVIDIA GB10',
        'render': {'engine': 'Blender Cycles (OptiX, denoised)', 'width': 960, 'height': 960, 'samples': 16},
        'timing': {
            'started_local': facts['started'],
            'wall_minutes': facts['minutes'],
            'note': 'From the first builder starting to the last correction finishing, including the second round.',
        },
        'agents': {
            'total': facts['agents'], 'concurrent': facts['concurrent_agents'],
            'builders': len(objects), 'reviewers': len(objects),
            'second_round': sum(o['second_round'] for o in objects),
            'tool_calls': facts['tool_calls'], 'subagent_tokens': facts['subagent_tokens'],
        },
        'technical_checks': {
            'usd_package_passes': sum(o['validation']['technical'] == 'pass' for o in objects),
            'checks_per_package': 25,
            'maximum_triangles': max(o['triangles'] for o in objects),
            'triangle_budget': 75000, 'material_budget': 8, 'package_budget_bytes': 8 * 1024 * 1024,
        },
        'method': (
            'Claude Opus 5.5 rebuilt each object in Blender from its reference picture and declared '
            'dimensions, one agent per object, 64 at a time. All agents shared one Blender kit '
            '(primitives, materials, studio renders, USDZ export and 25 package checks) that the '
            'coordinating Opus 5.5 session extended before the run. Each object had its own build '
            'script; no object code was shared. A second agent compared each build with its picture '
            'and corrected what it found, and the coordinator sent six objects through a third '
            'round after looking at all 128 side by side. Builders could not open the catalog builds, '
            'other models\' builds or other objects.'
        ),
        'limitations': [
            'These are corrected outputs, not first attempts: every object was reviewed and fixed by a second agent, and six by a third.',
            'The reviews were done by AI agents. No person has inspected these builds, and no score is published.',
            'Only 128 of the 1,280 objects were built, the first two of each category. Methods, hardware, renders and correction budgets differ from the other runs, so this is not a controlled model ranking.',
            'Declared dimensions win over the picture. Where they disagree, the build is squatter or taller than pictured (for example PLT-0001, ART-0001 and SHS-0002).',
            'Renders are square 960 px Cycles images with 16 denoised samples, lit by this run\'s own studio; the other runs\' images are 4:3. Lighting and framing differ.',
        ],
        'report': f'reports/{RUN}.json', 'report_markdown': f'reports/{RUN}.md',
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run', type=Path, required=True, help='run folder with objects/ and reports/run-facts.json')
    ap.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    run, output = args.run.resolve(), args.output.resolve()
    facts = read(run / 'reports/run-facts.json')

    before = {name: digest(output / name) for name in PROTECTED}
    document = read(output / 'benchmarks.json')
    benches = {b['id']: b for b in document['benches']}
    by_reference = {}
    for bench in benches.values():
        by_reference.setdefault(bench['reference_asset_id'], []).append(bench)
    historical = {(b['id'], e['id']): deepcopy(e) for b in benches.values() for e in b['entries'] if e['id'] != ENTRY}
    original_metadata = {b['id']: value_digest({k: v for k, v in b.items() if k != 'entries'}) for b in benches.values()}

    packages, images, objects, report_rows = [], [], [], []
    for brief_path in sorted(run.glob('objects/*/*/*/brief.json')):
        folder = brief_path.parent
        brief, meta = read(brief_path), read(folder / 'out/meta.json')
        validation = read(folder / 'out/validation.json')
        target = brief['id']
        matches = by_reference.get(target, [])
        if len(matches) != 1:
            raise ValueError(f'Expected one comparison for {target}, found {len(matches)}')
        bench = matches[0]
        bid = bench['id']
        if meta['id'] != target or meta['production']['model'] != MODEL:
            raise ValueError(f'Attribution mismatch: {target}')
        recorded = meta['validation']
        sealed_checks = {c['name']: c['ok'] for c in validation['checks']}
        if not (validation['passed'] and recorded['passed'] and recorded['package_passed'] and recorded['viewer_ok']
                and all(sealed_checks.values()) and sealed_checks == recorded['checks']):
            raise ValueError(f'Package validation failed or disagrees with the build record: {target}')
        usdz = folder / 'out/model.usdz'
        if digest(usdz) != meta['sha256'] or usdz.stat().st_size != meta['file_size_bytes']:
            raise ValueError(f'Package does not match its build record: {target}')
        if digest(output / bench['reference']) != digest(Path(brief['reference_path'])):
            raise ValueError(f'Built from a different picture than the comparison shows: {target}')
        dims = {k: round(meta['dimensions_m'][k], 3) for k in ('width', 'depth', 'height')}
        if any(abs(dims[k] - bench['dimensions_m'][k]) > 0.0015 for k in dims):
            raise ValueError(f'Dimensions differ from the comparison: {target}')
        checks = recorded['checks']
        prefix, number = target.split('-')
        aid = f'{prefix}-{ID_OFFSET + int(number):04d}'
        second_round = (folder / 'review/round-2-response.json').is_file()
        public_usdz = f'assets/benchmarks/{bid}/{ENTRY}.usdz'
        hero, rear = (f'previews/benchmarks/{bid}/{ENTRY}{suffix}.jpg' for suffix in ('', '-inspection'))
        packages.append((usdz, output / public_usdz))
        images.extend([(folder / 'out/hero.jpg', output / hero), (folder / 'out/inspect.jpg', output / rear)])
        geo = meta['geometry']
        placement_check = f"placement_{brief['placement_kind']}"
        entry = {
            'id': ENTRY, 'model': MODEL, 'harness': 'Claude Code', 'built_on': BUILT_ON,
            'method': METHOD + (SECOND_ROUND if second_round else ''),
            'run_id': RUN, 'asset_id': aid, 'title': f"{bench['title']}, {MODEL} Build", 'reference_build': False,
            'hero': hero, 'inspection': rear, 'dimensions_m': dims,
            'geometry': {'objects': geo['objects'], 'vertices': geo['vertices'], 'triangles': geo['triangles'],
                         'material_slots': geo['material_slots']},
            'validation': {
                'technical': 'pass' if recorded['passed'] else 'fail',
                'package_audit': 'pass' if recorded['package_passed'] else 'fail',
                'bounds': 'pass' if checks['bounds_match_dimensions'] else 'fail',
                'placement': 'pass' if checks[placement_check] else 'fail',
            },
            'recorded_attribution': {'author': MODEL, 'model': 'claude-opus-5-5', 'harness': 'Claude Code'},
            'render': {'engine': 'Blender Cycles', 'width': 960, 'height': 960, 'samples': 16},
            'usdz': public_usdz, 'file_size_bytes': meta['file_size_bytes'], 'sha256': meta['sha256'],
            'download_url': f'https://raw.githubusercontent.com/{REPOSITORY}/main/{public_usdz}',
        }
        bench['entries'] = [e for e in bench['entries'] if e['id'] != ENTRY] + [entry]
        objects.append({'category_path': bench['category_path'], 'validation': entry['validation'],
                        'triangles': geo['triangles'], 'second_round': second_round})
        review = folder / ('review/round-2-response.json' if second_round else 'review/round-1-response.json')
        remaining = read(review).get('remaining_differences', []) if review.is_file() else []
        report_rows.append({'asset_id': aid, 'reference_asset_id': target, 'comparison_id': bid,
                            'title': bench['title'], 'category_path': bench['category_path'],
                            'triangles': geo['triangles'], 'material_slots': geo['material_slots'],
                            'file_size_bytes': meta['file_size_bytes'], 'usdz_sha256': meta['sha256'],
                            'review_rounds': 2 if second_round else 1,
                            'remaining_differences_noted_by_ai_reviewer': remaining})

    if len(objects) != 128 or len({r['comparison_id'] for r in report_rows}) != 128:
        raise ValueError(f'Expected 128 distinct objects, found {len(objects)}')
    for (bid, eid), previous in historical.items():
        assert next(e for e in benches[bid]['entries'] if e['id'] == eid) == previous, (bid, eid)
    for bid, expected in original_metadata.items():
        assert value_digest({k: v for k, v in benches[bid].items() if k != 'entries'}) == expected, bid

    document['benches'] = sorted(benches.values(), key=lambda b: b['id'])
    document['bench_count'] = len(benches)
    document['registered_bench_count'] = len(benches) + len(document.get('unpublished_benches', []))
    document['generated_on'] = datetime.now(timezone.utc).date().isoformat()
    model_counts = Counter(e['model'] for b in benches.values() for e in b['entries'])
    model_ids = {e['model']: e['id'] for b in benches.values() for e in b['entries']}
    document['models'] = [{
        'id': model_ids[m], 'name': m, 'build_count': model_counts[m],
        'comparison_count': sum(any(e['model'] == m for e in b['entries']) for b in benches.values()),
        'category_count': len({b['category_path'] for b in benches.values() if any(e['model'] == m for e in b['entries'])}),
    } for m in sorted(model_counts)]
    context = public_run(facts, objects)
    document.setdefault('run_context', {})[ENTRY] = context
    summary = {'run_id': RUN, 'comparison_count': len(benches), 'entry_count': sum(model_counts.values()),
               'model_build_counts': dict(model_counts), 'package_count': len(packages),
               'package_bytes': sum(src.stat().st_size for src, _ in packages), 'image_jobs': len(images)}
    if args.dry_run:
        print(json.dumps(summary, indent=2))
        return

    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as executor:
        list(executor.map(lambda item: copy_package(*item), packages))
        list(executor.map(lambda item: web_image(*item), images))
    for bench in benches.values():
        for entry in bench['entries']:
            if entry['id'] == ENTRY:
                for key in ('hero', 'inspection', 'usdz'):
                    if not (output / entry[key]).is_file():
                        raise ValueError(f'Public link missing: {entry[key]}')
                if digest(output / entry['usdz']) != entry['sha256']:
                    raise ValueError(f'Copied package changed: {entry["usdz"]}')
    for name, expected in before.items():
        if digest(output / name) != expected:
            raise ValueError(f'Protected publication file changed: {name}')

    write(output / 'benchmarks.json', document)
    write(output / context['report'], {**context, 'objects': report_rows})
    lines = [
        '# Claude Opus 5.5 run context', '',
        context['method'], '',
        f"Published builds: **{len(objects)}**. {context['selection']} Every package passed the kit's "
        f"{context['technical_checks']['checks_per_package']} checks (format, scale, measurements, placement, "
        f"{context['technical_checks']['triangle_budget']:,}-triangle and "
        f"{context['technical_checks']['material_budget']}-material budgets) and loaded in the site's 3D viewer.", '',
        f"The run took about **{context['timing']['wall_minutes']} minutes** of wall time with "
        f"**{context['agents']['concurrent']}** agents working at once and **{context['agents']['total']}** in total "
        f"({context['agents']['builders']} builders, {context['agents']['reviewers']} reviewers, "
        f"{context['agents']['second_round']} third-round fixers). Packages are the final USDZ bytes; the site "
        'shows 900 px copies of the 960 px renders.', '',
        '## Comparability and limits', '',
        *['- ' + text for text in context['limitations']], '',
        'The machine-readable run context lists, for each object, the differences its AI reviewer said remain. '
        'They are notes, not a score.', '',
        f'[Machine-readable run context]({RUN}.json)', '',
    ]
    (output / context['report_markdown']).write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps({**summary, 'result': 'pass'}, indent=2))


if __name__ == '__main__':
    main()
