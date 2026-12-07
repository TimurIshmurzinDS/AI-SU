"""Evidence-bound basin execution profile over the existing parser orchestration."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid
from urllib.parse import unquote, urlsplit

from .full_run import RunLock, now_iso

ORDER = ('acquire', 'audit', 'normalize', 'ingest', 'verify')
CACHE_STAGES = {'acquire', 'normalize', 'ingest'}
SUCCESS = {'SUCCEEDED', 'VERIFIED_CACHED', 'REUSED_VERIFIED_SNAPSHOT', 'NOT_APPLICABLE'}
SECRET = re.compile(r'password|passwd|secret|token|api[_-]?key|credential|authorization|database_url|dsn', re.I)
PROJECT = Path(__file__).resolve().parents[3]


class ArtifactProofError(ValueError):
    pass


def file_sha(path):
    sha = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            sha.update(chunk)
    return sha.hexdigest()


def confined(root, value):
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('Path outside project is forbidden')
    return path


def redact(value, *, project_root=PROJECT):
    text = str(value)
    environment = dict(os.environ)
    from dotenv import dotenv_values
    for path in (Path(project_root)/'.env', Path(project_root)/'AI-For-Energy-parser/.env'):
        if path.is_file():
            environment.update({k:v for k,v in dotenv_values(path).items() if v})
    values = set()
    for key, secret in environment.items():
        if SECRET.search(key) and secret:
            values.add(secret)
            try:
                password = urlsplit(secret).password
                if password:values.add(unquote(password))
            except ValueError:pass
    for secret in sorted(values, key=len, reverse=True):
        if len(secret)>=6:text=text.replace(secret,'[REDACTED]')
        else:text=re.sub(r'(?<!\w)'+re.escape(secret)+r'(?!\w)','[REDACTED]',text)
    text = re.sub(r'([a-z][a-z0-9+.-]*://)[^\s/@]+:[^\s/@]+@', r'\1[REDACTED]@', text, flags=re.I)
    text = re.sub(r'([?&](?:sig|token|key|api_key|access_token)=)[^\s&"\']+', r'\1[REDACTED]', text, flags=re.I)
    return re.sub(r'((?:password|secret|token|api_key)["\s:=]+)[^\s,}\n]+', r'\1[REDACTED]', text, flags=re.I)


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf8')
    temporary.replace(path)


def command_for(root, stage):
    command = stage.get('command')
    if not isinstance(command, list) or len(command) < 2 or not all(isinstance(x, str) for x in command):
        raise ValueError('A project-script command array is required')
    if command[0] not in ('{python}', 'node', '{node}'):
        raise ValueError('Only the current Python or node project-script runners are allowed')
    script = confined(root, command[1])
    allowed = (root / 'scripts', root / 'AI-For-Energy-parser/scripts', root / 'AI-For-Energy-parser/src')
    suffixes = ('.py',) if command[0] == '{python}' else ('.js', '.mjs', '.cjs')
    if not any(script.is_relative_to(p.resolve()) for p in allowed) or script.suffix not in suffixes or not script.is_file():
        raise ValueError('Command must reference an existing project script')
    if stage.get('script_sha256') and file_sha(script) != stage['script_sha256']:
        raise ValueError('Catalog script SHA no longer matches')
    for arg in command[2:]:
        if SECRET.search(arg.split('=', 1)[0]) and arg.startswith('--'):
            raise ValueError('Credentials belong in environment, never catalog arguments')
        if re.search(r'[a-z][a-z0-9+.-]*://[^/@]+:[^/@]+@|[?&](?:sig|token|api_key)=', arg, re.I):
            raise ValueError('Secret-bearing URLs are forbidden in catalog commands')
        value = arg.split('=', 1)[-1]
        if not value.startswith(('http://', 'https://')) and (Path(value).is_absolute() or '..' in Path(value).parts):
            confined(root, value)
    executable = sys.executable if command[0] == '{python}' else shutil.which('node')
    if not executable:
        raise ValueError('Required runtime is unavailable')
    cwd = stage.get('cwd', 'project')
    if cwd not in ('project', 'parser'):
        raise ValueError('cwd must be project or parser')
    return [executable, str(script), *command[2:]], root if cwd == 'project' else root / 'AI-For-Energy-parser'


def load_catalog(path, root, selected):
    catalog = json.loads(path.read_text(encoding='utf8'))
    if catalog.get('schema_version') != 1 or not isinstance(catalog.get('pipelines'), list):
        raise ValueError('Unsupported basin catalog')
    pipelines = catalog['pipelines']; seen = set()
    for source in pipelines:
        identifier = source['id']
        if not re.fullmatch(r'[a-zA-Z0-9_.-]+', identifier) or identifier in seen:
            raise ValueError('Pipeline IDs must be unique stable identifiers')
        seen.add(identifier)
        stages = source['stages']
        if not isinstance(stages, dict) or set(stages) - set(ORDER):
            raise ValueError('Unknown pipeline stage')
        for name, stage in stages.items():
            if stage.get('availability', 'command') == 'command':
                command_for(root, stage)
            for artifact in [*stage.get('inputs', []), *stage.get('outputs', [])]:
                confined(root, artifact['path'])
                if artifact.get('sha256') and not re.fullmatch('[a-f0-9]{64}', artifact['sha256']):
                    raise ValueError('Invalid artifact SHA')
            for value in stage.get('preserve_paths', []):
                confined(root, value)
            if any(d not in stages or ORDER.index(d) >= ORDER.index(name) for d in stage.get('depends_on', [])):
                raise ValueError('Dependencies must refer to earlier stages of the same source')
    if selected:
        known = seen | {s.get('source_id') for s in pipelines}
        if set(selected) - known:
            raise ValueError('Unknown selected source ID')
        pipelines = [s for s in pipelines if s['id'] in selected or s.get('source_id') in selected]
    return catalog, pipelines


def run_profile(catalog_path, *, apply=False, source_ids=None, project_root=PROJECT, timeout_seconds=3600):
    root = Path(project_root).resolve(); path = confined(root, str(catalog_path))
    catalog, sources = load_catalog(path, root, source_ids)
    storage = root / 'AI-For-Energy-parser/storage/orchestration'
    run_id = 'basin-' + time.strftime('%Y%m%dT%H%M%S') + '-' + uuid.uuid4().hex[:8]
    folder = storage / 'basin-runs' / run_id
    report = {'run_id': run_id, 'mode': 'apply' if apply else 'plan', 'status': 'RUNNING' if apply else 'PLANNED',
              'started_at': now_iso(), 'catalog_sha256': file_sha(path),
              'scope_id': catalog.get('scope_id'), 'source_ids': [s['id'] for s in sources], 'stages': [],
              'report_path': str(folder / 'receipt.json')}
    if not apply:
        report['stages'] = [{'source_id': s['id'], 'stage_id': n, 'status': 'PLANNED',
            'availability': st.get('availability', 'command'), 'command': st.get('command'),
            'output_proofs_declared': len(st.get('outputs', [])), 'hashes_verified': False}
            for s in sources for n in ORDER if (st := s['stages'].get(n)) is not None]
        atomic_json(folder / 'receipt.json', report)
        return report
    memo = {}

    def proofs(artifacts, strict=True):
        result = []
        for artifact in artifacts:
            p = confined(root, artifact['path'])
            if not p.is_file():
                if strict:raise ArtifactProofError('Missing proof artifact: ' + artifact['path'])
                return None
            stat = p.stat(); key = (str(p), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            if key not in memo:memo[key] = file_sha(p)
            sha = memo[key]
            if artifact.get('sha256') and sha != artifact['sha256']:
                if strict:raise ArtifactProofError('Artifact SHA mismatch: ' + artifact['path'])
                return None
            result.append({'path': artifact['path'], 'sha256': sha, 'bytes': stat.st_size})
        return result

    with RunLock(storage / 'run-full.lock'):
        state_path = storage / 'basin-state.json'
        state = json.loads(state_path.read_text(encoding='utf8')) if state_path.exists() else {'stages': {}}
        folder.mkdir(parents=True, exist_ok=True)
        for source in sources:
            statuses = {}; previous = None
            for name in ORDER:
                if name not in source['stages']:continue
                stage = source['stages'][name]; key = source['id'] + '/' + name
                row = {'source_id': source['id'], 'provider_source_id': source.get('source_id'),
                       'parser_registry_source_id': source.get('parser_registry_source_id'),
                       'stage_id': name, 'status': 'RUNNING', 'started_at': now_iso()}
                report['stages'].append(row)
                atomic_json(folder / 'receipt.json', report)
                dependencies = stage.get('depends_on', [previous] if previous else [])
                previous = name
                try:
                    if source.get('blocked'):
                        kind = source['blocked'].get('kind', 'manual').upper()
                        row.update(status='BLOCKED_AUTH' if kind == 'AUTH' else 'BLOCKED_MANUAL', reason=redact(source['blocked'].get('reason', '')))
                    elif any(statuses.get(d) not in SUCCESS for d in dependencies):
                        row.update(status='BLOCKED_DEPENDENCY', dependencies=dependencies)
                    else:
                        availability = stage.get('availability', 'command')
                        inputs = proofs(stage.get('inputs', source.get('artifacts', [])))
                        outputs = stage.get('outputs', [])
                        pinned = bool(outputs) and all(a.get('sha256') for a in outputs)
                        output_proof = proofs(outputs, strict=False) if outputs else None
                        command = cwd = None
                        if availability == 'command':command, cwd = command_for(root, stage)
                        fingerprint = hashlib.sha256(json.dumps({'command': command, 'cwd': str(cwd),
                            'script_sha': file_sha(Path(command[1])) if command else None,
                            'inputs': inputs, 'source_id': source.get('source_id'),
                            'parser_registry_source_id': source.get('parser_registry_source_id'),
                            'scope_id': source.get('scope_id', catalog.get('scope_id')),
                            'boundary_sha256': source.get('boundary_sha256', catalog.get('boundary_sha256')),
                            'parameters': stage.get('parameters'), 'period': source.get('period')}, sort_keys=True).encode()).hexdigest()
                        row.update(input_proofs=inputs, fingerprint=fingerprint)
                        prior = state['stages'].get(key)
                        resumed = output_proof is not None and prior and prior.get('fingerprint') == fingerprint and prior.get('outputs') == output_proof
                        fixed = source.get('refresh_capability') == 'fixed_snapshot'
                        if name in CACHE_STAGES and resumed:
                            row.update(status='VERIFIED_CACHED', cache_basis='MATCHING_PRIOR_RUN', output_proofs=output_proof, live_destination_verified=False)
                        elif name in CACHE_STAGES and pinned and output_proof is not None and not prior:
                            row.update(status='REUSED_VERIFIED_SNAPSHOT', cache_basis='PINNED_CATALOG_OUTPUTS', output_proofs=output_proof, live_destination_verified=False)
                        elif availability in ('manual', 'blocked'):
                            row.update(status='BLOCKED_AUTH' if availability == 'blocked' else 'BLOCKED_MANUAL', reason=redact(stage.get('notes', availability)))
                        elif availability == 'not_applicable' and name != 'audit':
                            row['status'] = 'NOT_APPLICABLE'
                        elif availability == 'not_applicable' and name == 'audit':
                            # Real local proof audit even when a source needs no bespoke audit script.
                            row.update(status='SUCCEEDED', audit_method='SHA256_ALL_DECLARED_INPUTS', output_proofs=[])
                        elif fixed and name in ('acquire', 'normalize'):
                            row.update(status='BLOCKED_STALE_SNAPSHOT', reason='Needs versioned output and reviewed adapter; historical paths will not be overwritten')
                        elif (name == 'acquire' and pinned) or (stage.get('immutable') and pinned):
                            row.update(status='FAILED', error='Immutable snapshot missing or changed; historical reacquisition is not automatic')
                        else:
                            preserved = {}
                            preserve = list(stage.get('preserve_paths', []))
                            if name in ('audit', 'verify'):preserve += [a['path'] for a in outputs]
                            stage_folder = folder / source['id'] / name
                            stage_folder.mkdir(parents=True, exist_ok=True)
                            for index, value in enumerate(dict.fromkeys(preserve)):
                                original = confined(root, value)
                                if original.is_file():
                                    backup = stage_folder / f'before-{index}-{original.name}'
                                    shutil.copy2(original, backup); preserved[original] = backup
                            try:
                                completed = subprocess.run(command, cwd=cwd, shell=False, capture_output=True,
                                    text=True, encoding='utf8', errors='replace', timeout=timeout_seconds)
                                log = redact(completed.stdout + '\n' + completed.stderr, project_root=root)
                                (stage_folder / 'process.log').write_text(log, encoding='utf8')
                                row.update(return_code=completed.returncode, log_path=str(stage_folder / 'process.log'))
                                if completed.returncode:raise ValueError('Stage subprocess failed; inspect sanitized log')
                                fresh = proofs([{'path': a['path']} for a in outputs])
                                row.update(status='SUCCEEDED', output_proofs=fresh)
                            finally:
                                archives = []
                                for index, (original, backup) in enumerate(preserved.items()):
                                    if original.is_file():
                                        after = stage_folder / f'after-{index}-{original.name}'
                                        shutil.copy2(original, after)
                                        archives.append({'original': original.relative_to(root).as_posix(),
                                            'before_sha256': file_sha(backup), 'after_sha256': file_sha(after), 'after_path': str(after)})
                                        for output in row.get('output_proofs', []):
                                            if confined(root, output['path']) == original:
                                                output['original_output_path'] = output['path']
                                                output['path'] = after.relative_to(root).as_posix()
                                    shutil.copy2(backup, original)
                                row['preserved_historical_outputs'] = archives
                        if row['status'] in SUCCESS and row.get('output_proofs'):
                            state['stages'][key] = {'fingerprint': fingerprint, 'outputs': row['output_proofs'], 'run_id': run_id}
                            atomic_json(state_path, state)
                except ArtifactProofError as exc:
                    availability = stage.get('availability', 'command')
                    status = ('BLOCKED_AUTH' if availability == 'blocked' else 'BLOCKED_MANUAL') if availability in ('blocked', 'manual') else (
                        'BLOCKED_STALE_SNAPSHOT' if source.get('refresh_capability') == 'fixed_snapshot' and name in CACHE_STAGES else 'FAILED')
                    row.update(status=status, error=redact(str(exc)))
                except subprocess.TimeoutExpired as exc:
                    row.update(status='FAILED', error='Stage timeout', timeout_seconds=timeout_seconds)
                    log = redact((exc.stdout or b'').decode('utf8', 'replace') if isinstance(exc.stdout, bytes) else exc.stdout or '')
                    (folder / (source['id'] + '-' + name + '-timeout.log')).write_text(log, encoding='utf8')
                except Exception as exc:
                    row.update(status='FAILED', error=redact(str(exc)))
                statuses[name] = row['status']; row['finished_at'] = now_iso()
                atomic_json(folder / 'receipt.json', report)
        report['status'] = 'SUCCEEDED' if all(r['status'] in SUCCESS for r in report['stages']) else 'PARTIAL'
        report['finished_at'] = now_iso()
        atomic_json(folder / 'receipt.json', report)
    return report
