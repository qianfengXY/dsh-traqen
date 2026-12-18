"""Semantic metadata only: no configuration values, source export or model client."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def mapper_sql_signatures(repo, commit):
    """Read only committed mapper XML blobs; never checkout/resolve entities or copy SQL.

    Nonstandard resource locations and runtime/dynamic SQL resolution are not claimed.
    The return value contains namespace + digest only, never SQL text/literal values.
    """
    from snapshot import repository_options, repository_context, git_environment
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('Pinned SQL revision required')
    git_root, project_prefix = repository_context(repo)
    command = ['git', *repository_options(git_root), '-C', str(git_root)]
    env = git_environment()
    listing = subprocess.run([*command, 'ls-tree', '-r', '-z', commit], env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=30).stdout
    if len(listing) > 16 * 1024 * 1024:
        raise ValueError('Mapper listing limit')
    result, references = {}, {}
    for row in listing.split(b'\0'):
        if not row:
            continue
        header, raw_name = row.split(b'\t', 1)
        name = raw_name.decode('utf8')
        if project_prefix and not name.startswith(project_prefix): continue
        mode, kind, blob = header.decode().split()
        if not re.fullmatch(r'(?:[^/]+/)*src/main/resources/(?:.+/)?(?:[^/]*Mapper\.xml|(?:mapper|mappers)/.+\.xml)', name):
            continue
        if mode not in ('100644', '100755') or kind != 'blob' or '..' in name.split('/'):
            raise ValueError('Ordinary mapper blob required')
        process = subprocess.Popen([*command, 'cat-file', 'blob', blob], env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            raw = process.stdout.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024 or b'<!ENTITY' in raw.upper():
                raise ValueError('Mapper size/entities unsupported')
            if process.wait(timeout=30):
                raise ValueError('Cannot read mapper blob')
        finally:
            process.stdout.close()
            if process.poll() is None:
                process.kill()
            process.wait()
        root = ET.fromstring(raw)  # stdlib does not fetch external DTDs.
        namespace = root.get('namespace', '')
        if root.tag != 'mapper' or not re.fullmatch(r'[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+', namespace):
            continue
        def sql_text(text):
            return ' '.join(re.findall(r'''"(?:""|[^"])*"|'(?:''|[^'])*'|[^\s]+''', text or ''))
        def canonical(node):
            # Ignore XML comments/positions/formatting, retain literal and dynamic SQL AST data.
            return [node.tag, sorted(node.attrib.items()), sql_text(node.text),
                    [[canonical(child), sql_text(child.tail)] for child in node]]
        result.setdefault(namespace, []).append(digest(canonical(root)))
        refs=references.setdefault(namespace,set())
        for element in root.iter():
            for attribute in ('refid','resultMap','extends'):
                value=element.get(attribute,'')
                if '.' in value and '${' not in value: refs.add(value.rsplit('.',1)[0])
                if '${' in value: refs.add('*dynamic*')
    local={key:digest(sorted(values)) for key,values in result.items()}
    output={}
    for key in local:
        seen,todo=set(),[key]
        while todo:
            item=todo.pop()
            if item in seen: continue
            seen.add(item)
            todo.extend((set(local) if '*dynamic*' in references.get(item,set()) else references.get(item,set()))-seen)
        output[key]=digest({name:local.get(name,'missing-namespace') for name in sorted(seen)})
    return output


def referenced_config_signatures(repo, commit, index):
    """Git returns matched key NAMES only; values are never returned/copied/exported.

    Covers ordinary properties and indentation-based scalar YAML mappings; profile,
    environment and dynamic/list YAML resolution are explicitly not runtime claims.
    """
    from snapshot import repository_options, repository_context, git_environment
    if not re.fullmatch(r'[0-9a-f]{40}', commit): raise ValueError('Pinned config revision required')
    keys = {str(n.get('key') or n.get('name') or '') for n in index.get('nodes', []) if n.get('kind') == 'config'}
    keys = {k for k in keys if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,255}', k)}
    if not keys: return {}
    if len(keys)>512: raise ValueError('Referenced configuration key limit')
    git_root, project_prefix = repository_context(repo)
    command=['git',*repository_options(git_root),'-C',str(git_root)]
    listing=subprocess.run([*command,'ls-tree','-r','-z',commit],env=git_environment(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=30).stdout
    found=set()
    for row in listing.split(b'\0'):
        if not row: continue
        header, raw_name=row.split(b'\t',1); name=raw_name.decode(); mode,kind,_blob=header.decode().split()
        if project_prefix and not name.startswith(project_prefix): continue
        if not re.fullmatch(r'(?:[^/]+/)*src/main/resources/(?:[^/]+/)*[^/]+\.(?:properties|yml|yaml)',name): continue
        if mode not in ('100644','100755') or kind!='blob': raise ValueError('Ordinary config metadata source required')
        yaml=name.endswith(('.yaml','.yml'))
        # -o is essential: only the key prefix, NEVER a value or a whole source line.
        pattern='^[[:blank:]]*[A-Za-z_][A-Za-z0-9_.-]*[[:blank:]]*'+(':' if yaml else '[=:]')
        process=subprocess.run([*command,'grep','--no-textconv','-I','-h','-n','-o','-E',pattern,commit,'--',name],env=git_environment(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=30)
        if process.returncode not in (0,1) or len(process.stdout)>1024*1024: raise ValueError('Configuration key metadata limit')
        stack=[]
        for line in process.stdout.decode().splitlines():
            _line,text=line.split(':',1); match=re.fullmatch(r'([ \t]*)([A-Za-z_][A-Za-z0-9_.-]*)[ \t]*[=:]',text)
            if not match: continue
            spaces,key=match.groups()
            if yaml:
                if '\t' in spaces: raise ValueError('Tab-indented YAML key metadata unsupported')
                level=len(spaces)
                while stack and stack[-1][0]>=level: stack.pop()
                stack.append((level,key)); key='.'.join(item[1] for item in stack)
            found.add(key)
    return {key: key in found for key in sorted(keys)}


def enrich_fingerprints(index, facts, methods, sql=None, config=None):
    """Per-method referenced members and source type schemas, never all sibling methods.

    API-typed DTO/schema uses include fields and annotations, but method additions
    do not alter a type schema. Ambiguous source aliases expand conservatively.
    """
    sql = sql or {}
    config = config or {}
    node_by_id={n['id']:n for n in index.get('nodes',[])}
    owner_keys, method_keys = {}, {}
    for e in index.get('edges',[]):
        if e.get('kind')!='reads_config': continue
        source=node_by_id.get(e['from'],{}); target=node_by_id.get(e['to'],{}); key=target.get('key') or target.get('name')
        if key in config:
            method_keys.setdefault(e['from'],set()).add(key)
            if source.get('className') and source.get('symbolKind') != 'method': owner_keys.setdefault(source['className'],set()).add(key)
    owners, aliases = {}, {}
    for name, info in facts.items():
        if not info.get('supported'):
            continue
        for owner in info.get('types', []):
            owners[owner] = info
            for alias in (owner, owner.rsplit('.', 1)[-1]):
                aliases.setdefault(alias, set()).add(owner)
    output = {}
    for node in index.get('nodes', []):
        identity = node['id']
        if identity not in methods:
            continue
        owner = node.get('className')
        info = owners.get(owner, {})
        semantic = info.get('semanticTypes', {}).get(owner)
        canon = lambda value: re.sub(r'\b(?:[a-z_$][\w$]*\.)+', '', re.sub(r'\s+', '', str(value)))
        records = [m for m in info.get('methods', []) if m.get('className') == owner and m.get('methodName') == node.get('methodName') and [canon(p) for p in m.get('parameterTypes', [])] == [canon(p) for p in node.get('paramTypes', [])]]
        if semantic and len(records) == 1 and 'usedNames' in records[0]:
            used = set(records[0]['usedNames']) | set(semantic.get('headerNames', []))
            field_names = set(used)
            for name in used:
                match = re.fullmatch(r'(?:get|set|is)([A-Z].*)', name)
                if match: field_names.add(match[1][0].lower() + match[1][1:])
            selected = {name: value for name, value in semantic.get('fields', {}).items() if name in field_names}
            for value in selected.values(): used.update(value.get('usedNames', []))
            own = {'header': semantic['headerSha256'], 'fields': {name: value['sha256'] for name, value in selected.items()}}
            imports = [name for name in info.get('importNames', []) if name.endswith('.*') or name.rsplit('.', 1)[-1] in used]
        else:
            # Older/incomplete metadata is fail-closed and cannot invent precise reuse.
            used = set(info.get('usedNames', []))
            own = {'legacyApi': info.get('apiSha256')}
            imports = [info.get('importsSha256')]
        found, todo = set(), [candidate for name in used for candidate in aliases.get(name, set()) if candidate != owner]
        while todo:
            candidate = todo.pop()
            if candidate in found or candidate == owner or candidate not in owners: continue
            found.add(candidate)
            target = owners[candidate].get('semanticTypes', {}).get(candidate, {})
            for name in target.get('schemaNames', owners[candidate].get('usedNames', [])):
                todo.extend(aliases.get(name, set()) - found - {owner})
        output[identity] = digest({'method': methods[identity], 'owner': own, 'imports': imports, 'types': {
            candidate: {'schema': owners[candidate].get('semanticTypes', {}).get(candidate, {}).get('schemaSha256', owners[candidate].get('apiSha256')),
                        'sql': sql.get(candidate), 'referencedKeys': {key: config[key] for key in sorted(owner_keys.get(candidate, set()))}} for candidate in sorted(found)},
            'mapperSql': sql.get(owner), 'referencedKeys': {key: config[key] for key in sorted(method_keys.get(identity, set()) | owner_keys.get(owner, set()))}})
    return output


def model_source_facts(index, snapshot, facts):
    """Bounded indexed Java windows only, with stateful literal/comment redaction."""
    def redact(text):
        out, i, state = [], 0, None
        while i < len(text):
            c = text[i]
            if state == 'line':
                if c == '\n': state = None; out.append(c)
                i += 1; continue
            if state == 'comment':
                if text.startswith('*/', i): state = None; i += 2; continue
                if c == '\n': out.append(c)
                i += 1; continue
            if state == 'block':
                if text.startswith('"""', i): state = None; i += 3; continue
                if c == '\n': out.append(c)
                i += 1; continue
            if state in ('"', "'"):
                if c == '\\': i += 2; continue
                if c == state: state = None
                if c == '\n': out.append(c)
                i += 1; continue
            if text.startswith('//', i): state = 'line'; i += 2; continue
            if text.startswith('/*', i): state = 'comment'; i += 2; continue
            if text.startswith('"""', i): state = 'block'; out.append('"<literal>"'); i += 3; continue
            if c in ('"', "'"): state = c; out.append('"<literal>"'); i += 1; continue
            out.append(c); i += 1
        return re.sub(r'\b(?:0x[0-9a-fA-F]+|\d+(?:\.\d+)?[fFdDlL]?)\b', '<number>', ''.join(out)).splitlines()
    # Bundle hashes attest bytes, not field types. Validate before projecting
    # source facts into model input; numeric literals must never masquerade as
    # identifiers or hashes. Missing optional fields remain absent.
    types = {}
    for name, fact in facts.items():
        if not isinstance(fact, dict):
            raise ValueError('Invalid model source facts')
        for key in ('types', 'declaredNames', 'usedNames'):
            if key in fact and (not isinstance(fact[key], list) or
                                any(type(item) is not str for item in fact[key])):
                raise ValueError('Invalid model source facts')
        if 'apiSha256' in fact and (type(fact['apiSha256']) is not str or
                                   not re.fullmatch(r'[0-9a-f]{64}', fact['apiSha256'])):
            raise ValueError('Invalid model source facts')
        for owner in fact.get('types', []):
            item = {'file': name}
            if 'apiSha256' in fact:
                item['apiSha256'] = fact['apiSha256']
            for source, target in (('declaredNames', 'names'), ('usedNames', 'usedTypes')):
                if source in fact:
                    item[target] = fact[source][:200]
            types[owner] = item
    from runtime.viewer.winpaths import io_path
    snapshot = io_path(snapshot)
    files, windows, total = {}, {}, 0
    for node in index.get('nodes', []):
        if node.get('sourceSet') == 'test' or node.get('kind') not in ('symbol', 'entrypoint'): continue
        a = node.get('evidence')
        if not isinstance(a, dict): continue
        name = a.get('file', '')
        if not name.endswith('.java') or '/src/main/java/' not in '/' + name: continue
        raw_target = snapshot / name
        if Path(name).is_absolute() or '..' in Path(name).parts or any(p.is_symlink() for p in (raw_target,*raw_target.parents) if p.is_relative_to(snapshot)): continue
        target = raw_target.resolve()
        if not target.is_relative_to(snapshot.resolve()) or target.is_symlink() or not target.is_file() or target.stat().st_size > 1024*1024: continue
        if name not in files: files[name] = redact(target.read_text())
        lines = files[name]; start = a.get('startLine', 0); end = a.get('endLine', -1)
        chosen = [{'line': i+1, 'text': lines[i].strip()[:180]} for i in range(max(0,start-1), min(end,len(lines))) if i+1 == start or '<literal>' in lines[i] or re.search(r'\b(if|throw|assert|validate|check|return)\b', lines[i])][:8]
        item = {'file': name, 'lines': chosen}
        total += len(json.dumps(item).encode())
        if total > 2*1024*1024: break
        windows[node['id']] = item
    return {'methods': windows, 'types': types, 'privacy': 'indexed production windows only; strings/text-blocks/chars/numbers/comments redacted; no config values or SQL text'}
