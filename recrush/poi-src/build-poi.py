#!/usr/bin/env python3
"""ReCrush – budowa offline'owej bazy miejsc z OpenStreetMap (dane © współtwórcy OpenStreetMap, ODbL).

Użycie:
  build-poi.py --expr cats.json                 → wypisuje wyrażenia dla `osmium tags-filter`
  build-poi.py <wejście.osm.pbf> cats.json <katalog_wyjściowy>

Kategorie (cats.json z tools/poi-cats.js) zawierają te same zapytania Overpass, których apka używa online,
np. nwr["amenity"="restaurant"]["cuisine"~"italian|pizza"] – skrypt interpretuje je tak samo jak Overpass.
Wynik: index.json + kafelki <lat>_<lon>.json (siatka T stopni); wiersz = [nazwa, lat, lon, [kategorie], ulica,
miasto, godziny, www, telefon, kuchnia, fee, charge] (puste pola z końca obcięte).
"""
import json, os, re, sys, datetime, hashlib
from collections import defaultdict

T = 0.5          # rozmiar kafelka w stopniach
COND = re.compile(r'\["([^"]+)"(?:(=|!=|~)"([^"]*)")?\]')


def parse_query(q):
    if not q.startswith('nwr'):
        raise ValueError('nieobsługiwane zapytanie: ' + q)
    conds, rest = [], q[3:]
    pos = 0
    for m in COND.finditer(rest):
        if m.start() != pos:
            raise ValueError('nie rozumiem fragmentu zapytania: ' + q)
        k, op, v = m.group(1), m.group(2), m.group(3)
        conds.append((k, op or 'has', re.compile(v) if op == '~' else v))
        pos = m.end()
    if pos != len(rest) or not conds:
        raise ValueError('nie rozumiem zapytania: ' + q)
    return conds


def match(conds, tags):
    for k, op, v in conds:
        val = tags.get(k)
        if op == 'has':
            if val is None: return False
        elif op == '=':
            if val != v: return False
        elif op == '!=':
            if val == v: return False
        elif op == '~':
            if val is None or not v.search(val): return False
    return True


def load_cats(path):
    cats = json.load(open(path, encoding='utf-8'))
    for c in cats:
        c['parsed'] = [parse_query(q) for q in c['q']]
    return cats


def osmium_expr(cats):
    by_key = defaultdict(set)
    for c in cats:
        for conds in c['parsed']:
            eq = next(((k, v) for k, op, v in conds if op == '='), None)
            if not eq:
                raise ValueError(f'zapytanie bez warunku k=v (nie da się wstępnie przefiltrować): {c["id"]}')
            by_key[eq[0]].add(eq[1])
    return ' '.join(f'nwr/{k}=' + ','.join(sorted(vs)) for k, vs in sorted(by_key.items()))


def build(pbf, cats_path, out):
    import osmium
    cats = load_cats(cats_path)
    ids = [c['id'] for c in cats]
    found = {}   # klucz deduplikacji → wiersz

    def handle(tags, lat, lon):
        name = tags.get('name')
        if not name or lat is None: return
        is_chain = 'brand' in tags or 'brand:wikidata' in tags
        cs = [i for i, c in enumerate(cats)
              if not (c['food'] and is_chain) and any(match(p, tags) for p in c['parsed'])]
        if not cs: return
        key = (name.lower(), round(lat * 500), round(lon * 500))
        if key in found:
            found[key][3] = sorted(set(found[key][3]) | set(cs)); return
        street = ' '.join(x for x in [tags.get('addr:street') or tags.get('addr:place'), tags.get('addr:housenumber')] if x)
        row = [name, round(lat, 5), round(lon, 5), cs, street, tags.get('addr:city', ''), tags.get('opening_hours', ''),
               tags.get('website') or tags.get('contact:website') or tags.get('url') or '',
               tags.get('phone') or tags.get('contact:phone') or '', tags.get('cuisine', ''), tags.get('fee', ''), tags.get('charge', '')]
        while row and row[-1] == '': row.pop()
        found[key] = row

    def centroid(locs):
        pts = [(l.lat, l.lon) for l in locs if l.valid()]
        if not pts: return None, None
        return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)

    class H(osmium.SimpleHandler):
        def node(self, n):
            if 'name' in n.tags: handle(dict(n.tags), n.location.lat, n.location.lon)

        def way(self, w):
            if 'name' not in w.tags: return
            lat, lon = centroid(nd.location for nd in w.nodes)
            handle(dict(w.tags), lat, lon)

        def area(self, a):
            if a.from_way() or 'name' not in a.tags: return      # zamknięte linie obsługuje way()
            for ring in a.outer_rings():
                lat, lon = centroid(nd.location for nd in ring)
                handle(dict(a.tags), lat, lon)
                break

    H().apply_file(pbf, locations=True)

    tiles = defaultdict(list)
    for row in found.values():
        tiles[f'{int(row[1] // T)}_{int(row[2] // T)}'].append(row)
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):
        if f.endswith('.json'): os.remove(os.path.join(out, f))
    hashes = {}
    for k, rows in tiles.items():
        rows.sort(key=lambda r: (r[1], r[2]))
        body = json.dumps(rows, ensure_ascii=False, separators=(',', ':'))
        hashes[k] = hashlib.sha1(body.encode('utf-8')).hexdigest()[:10]   # apka pobiera przy aktualizacji tylko zmienione kafelki
        with open(os.path.join(out, k + '.json'), 'w', encoding='utf-8') as fh:
            fh.write(body)
    lats = [r[1] for r in found.values()] or [0]; lons = [r[2] for r in found.values()] or [0]
    counts = [0] * len(cats)
    for r in found.values():
        for i in r[3]: counts[i] += 1
    idx = {'v': 1, 'cc': 'PL', 'T': T, 'date': datetime.date.today().isoformat(), 'cats': ids,
           'bbox': [min(lats), min(lons), max(lats), max(lons)], 'tiles': {k: len(v) for k, v in sorted(tiles.items())}, 'h': dict(sorted(hashes.items()))}
    with open(os.path.join(out, 'index.json'), 'w', encoding='utf-8') as fh:
        json.dump(idx, fh, ensure_ascii=False, separators=(',', ':'))
    print(f'miejsc: {len(found)}, kafelków: {len(tiles)}')
    for i, c in enumerate(ids): print(f'  {c}: {counts[i]}')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--expr':
        print(osmium_expr(load_cats(sys.argv[2])))
    elif len(sys.argv) == 4:
        build(*sys.argv[1:])
    else:
        print(__doc__); sys.exit(2)
