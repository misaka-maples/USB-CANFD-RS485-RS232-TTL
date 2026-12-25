"""Audit Rev D bare-board same-layer copper clearances, in millimetres.

Run with Python 3.10+, gerbonara 1.6.3 and Shapely 2:
    python check_clearance.py [path/to/revC]
    python check_clearance.py --gerber path/to/Gerber.zip --ipc path/to/test.ipc
    python check_clearance.py --gerber CANable_CANFD_PCB1_Gerber.zip --flying

This is a nominal layout measurement, not a safety rating or a creepage test.
Inputs must come from the same export. Assumes metric positive copper layers
and the EasyEDA Pro IPC-D-356A convention (CUST 0, XY in tenths of a mil).
The --flying option is for the original CANable export with no IPC file.
U = USB/TTL, F = isolated/field side, ? = unassigned. UF distances exclude
unassigned copper, which is measured separately. Only the minimum per net
pair is shown for pairs within 2 mm, plus nearest neighbours for outliers.
No drilling subtraction, solder mask, stack-up, fasteners, populated parts
or process tolerances. The curve tolerance controls tessellation; printed
digits are not guaranteed physical accuracy. Do not infer a voltage rating.
"""
import argparse
from collections import defaultdict
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile

from gerbonara import GerberFile
from gerbonara.utils import approximate_arc
from shapely import LineString, Point, Polygon, STRtree, box, union_all
from shapely.ops import nearest_points


# Explicit reference-domain assignment avoids guessing by copper position:
# TTL and its GND pin are on the USB side even at the far end of the board.
USB = set("""C28 C31 C32 C33 C34 C44 C45 C46 C47 C49 C50 C51 C52 C53 C54 C55
C56 C57 C58 C59 C61 C62 C63 C65 C66 C67 C68 C69 D18 D19 D20 R60 R61 R62 U39 D13 D14 D15 F1 J1 K1 K2 LED8 LED9 LED10 LED11 Q5 Q6 R1 R2 R14
R15 R18 R19 R20 R25 R28 R29 R30 R31 TP1 U5 U17 U22 U24 U27 U33 U38 X3 SW1
PAD1 PAD2 PAD3 PAD4""".split())
FIELD = set("""C35 C36 C38 C39 C40 C41 C42 C43 C48 C64 C60 D6 D16 D17 F2 F3 K3 K4 Q7
R32 R33 R34 R35 R38 R39 R40 R41 R42 R44 R45 R54 R55 R56 R57 R58 R59 SW2 SW3 SW4 U4 U20 U26 U32
D1 D2 D3 D4""".split())
SPLIT = {
    'CN7': 'FFFFFFFUUU', 'U37': 'UU?FFF', 'U8': 'UUUUUUUUFFFFFFFF', 'U35': 'UUUUFFFF',
    **{f'R{i}': 'FU' for i in range(48,54)},  # unpopulated isolation bypasses
}


def domain(ref, pin):
    if ref in USB:
        return 'U'
    if ref in FIELD:
        return 'F'
    if ref in SPLIT and pin.isdigit() and 1 <= int(pin) <= len(SPLIT[ref]):
        return SPLIT[ref][int(pin)-1]
    return '?'


def read_ipc(path):
    lines = path.read_text(encoding='ascii').splitlines()
    if not any('UNITS' in line and 'CUST 0' in line for line in lines):
        raise ValueError('IPC-D-356A with CUST 0 units required')
    for row in lines:
        if row[:3] not in ('317','327'):
            continue
        ref, pin = row[20:26].strip(), row[27:31].strip()
        net = row[3:20].strip()
        if net == 'N/C':
            net = f'NC:{ref}.{pin}'
        xy = (int(row[42:49])*.00254, int(row[50:57])*.00254)
        layers = {'00':'TB','01':'T','02':'B'}[row[39:41]]
        yield ref,pin,net,xy,layers


def read_flying(z):
    data=json.loads(z.read('FlyingProbeTesting.json'))
    if data['lengthUnit'] != 'mil':
        raise ValueError('expected mil flying probe data')
    seen=set()
    for _,label,x,y,layer,kind,net,*rest in data['pins']['rows']:
        ref,pin=label.rsplit('_',1)
        key=(ref,pin,net,(x*.0254,y*.0254),'TB' if kind=='DIP' else layer)
        if key not in seen:
            yield key
            seen.add(key)
    # The original JSON names pads but not vias. Link islands through
    # plated via centres read from the accompanying metric drill file.
    drill=z.read('Drill_PTH_Through_Via.DRL').decode('ascii')
    if 'METRIC,' not in drill:
        raise ValueError('expected metric via drill file')
    for line in drill.splitlines():
        if line.startswith(('X','Y')):
            m=re.fullmatch(r'X(-?[0-9.]+)Y(-?[0-9.]+)',line)
            if not m:
                raise ValueError(f'unrecognised via drill {line}')
            yield 'VIA','',None,tuple(map(float,m.groups())),'TB'


def identify(probes):
    # Rev D: 1/2 on USB side; 4/6 and the isolated reserve 5 on field side.
    nets=defaultdict(set)
    unknown=set()
    for ref,pin,net,xy,layers in probes:
        if ref != 'VIA':
            side = domain(ref,pin)
            if side == '?':
                unknown.add(ref)
            else:
                nets[net].add(side)
    if not probes:
        raise ValueError('no pads')
    conflicts = {k for k,v in nets.items() if len(v) > 1}
    if conflicts:
        raise ValueError(f'unexpected nets spanning both domains: {conflicts}')
    return {n: next(iter(v)) for n,v in nets.items()}, sorted(unknown)


def shape(p, eps):
    name = type(p).__name__
    if name in ('Line','Arc','Circle'):
        if name == 'Circle':
            g, r = Point(p.x,p.y), p.r
        else:
            r = p.width/2
            xy = [(p.x1,p.y1), (p.x2,p.y2)]
            if name == 'Arc' and math.dist((p.cx,p.cy),xy[0]) > 0:
                xy = list(approximate_arc(p.cx,p.cy,p.x1,p.y1,p.x2,p.y2,
                                          p.clockwise,max_error=eps))
                xy[-1] = (p.x2,p.y2)
            g = LineString(xy) if len(xy)>1 else Point(xy[0])
        if r <= 0:
            return Polygon()
        n = max(8,math.ceil(math.pi/(4*math.acos(1-min(1,eps/r)))))
        return g.buffer(r,quad_segs=n)
    if name == 'Rectangle':
        # Gerbonara 1.6.3 Rectangle.to_arc_poly() is not a rotated rectangle.
        c,si = math.cos(p.rotation),math.sin(p.rotation)
        return Polygon([(p.x+c*x-si*y,p.y+si*x+c*y) for x,y in
                        ((-p.w/2,-p.h/2),(-p.w/2,p.h/2),(p.w/2,p.h/2),(p.w/2,-p.h/2))])
    if name != 'ArcPoly':
        raise ValueError(f'unsupported Gerber primitive {name}')
    coords = p.to_arc_poly().approximate_arcs(max_error=eps).outline
    if len(coords)<3:
        return Polygon()
    q = Polygon(coords)
    return q if q.is_valid else q.buffer(0)


def polygons(g):
    if g.is_empty:
        return
    if g.geom_type == 'Polygon':
        yield g
    elif hasattr(g, 'geoms'):
        for h in g.geoms:
            yield from polygons(h)


def layer(z, code, eps):
    name, = (k for k in z.namelist() if k.upper().endswith('.G'+code+'L'))
    src = z.read(name).decode('ascii')
    if '%MOMM*%' not in src or '%IPNEG' in src:
        raise ValueError('expected mm positive copper image')
    f = GerberFile.from_string(src)
    atoms = (p for o in f.objects for p in o.to_primitives())
    result = Polygon()
    for dark, group in itertools.groupby(atoms, key=lambda p: p.polarity_dark):
        ink = union_all([shape(p,eps) for p in group])
        result = result.union(ink) if dark else result.difference(ink)
    return list(polygons(result))


def classify(copper, samples, domains):
    spatial = {k:STRtree(g) for k,g in copper.items()}
    names = defaultdict(set)
    links = []
    for ref,pin,net,xy,layers in samples:
        ids=[]
        for code in layers:
            hits = spatial[code].query(Point(xy),predicate='intersects')
            if len(hits) != 1:
                raise ValueError(f'probe on {len(hits)} islands: {code}, {net}, {xy}')
            key=(code,hits[0])
            ids.append(key)
            if net:
                names[key].add(net)
        if len(ids)==2:
            links.append(ids)
    while True:
        changed=False
        for a,b in links:
            if names[a] != names[b]:
                names[a] = names[b] = names[a] | names[b]
                changed=True
        if not changed:
            break
    result = {k:{'U': [], 'F': [], '?': []} for k in copper}
    for code,polys in copper.items():
        for i,g in enumerate(polys):
            if len(names[code,i])>1:
                raise ValueError(f'possible copper bridge: {code}, {names[code,i]}')
            net = next(iter(names[code,i]),f'unassigned:{i}')
            result[code][domains.get(net,'?')].append((net,g))
    return result


def local_gaps(groups,probes):
    # Local not global, especially for R51 (GND/AGND). Clip to a narrow
    # window spanning the pad centres and extending 0.44 mm in Y.
    result={}
    for n in range(48,54):
        ref=f'R{n}'
        pins={pin:(net,xy) for r,pin,net,xy,_ in probes if r==ref}
        if not pins:
            continue
        left,(x,y)=pins['2']
        right,(x2,y2)=pins['1']
        region=box(x,y-.44,x2,y2+.44)
        def local(side,net):
            return [(name,g.intersection(region)) for name,g in groups[side]
                    if name==net and g.intersects(region)]
        result[ref]=cross_distances(local('U',left),local('F',right))[0]
    return result


def cross_distances(a,b):
    if not a or not b:
        return []
    tree = STRtree([g for _,g in b])
    best = {}
    for n,g in a:
        candidates = tree.query(g,predicate='dwithin',distance=2.0)
        if not len(candidates):
            candidates = [tree.nearest(g)]
        for i in candidates:
            m,h = b[i]
            d = g.distance(h)
            if (n,m) not in best or d<best[n,m][0]:
                best[n,m] = d,g,h
    records=[]
    for (n,m),(d,g,h) in best.items():
        p,q = nearest_points(g,h)
        records.append(dict(net1=n,net2=m,mm=round(d,6),
                            xy1=[round(v,6) for v in p.coords[0]],
                            xy2=[round(v,6) for v in q.coords[0]]))
    return sorted(records,key=lambda r:r['mm'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',nargs='?',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--gerber',type=Path)
    source=parser.add_mutually_exclusive_group()
    source.add_argument('--ipc',type=Path)
    source.add_argument('--flying',action='store_true')
    parser.add_argument('--eps',type=float,default=.0001,
                        help='approximate chord tolerance in mm')
    parser.add_argument('--json',type=Path)
    parser.add_argument('--minimum',type=float,help='fail below nominal mm or on unknown references/unassigned copper')
    args=parser.parse_args()
    if not (0 < args.eps <= .005):
        parser.error('eps must be positive and no greater than 0.005 mm')
    gerber=args.gerber or args.root/'fab/Gerber.zip'
    if not args.ipc and not args.flying:
        args.ipc, = (args.root/'validation').glob('*.356a')
    sources = {p.name:hashlib.sha256(p.read_bytes()).hexdigest()
               for p in [gerber,args.ipc] if p}
    with ZipFile(gerber) as z:
        probes=list(read_flying(z) if args.flying else read_ipc(args.ipc))
        nets,unknown = identify(probes)
        report = {'input_sha256':sources,'tolerance_mm':args.eps,
                  'probe_count':len(probes),'unknown_refs':unknown,
                  'net_domains':dict(sorted(nets.items())),'layers':{}}
        print('Probes:',len(probes),'unknown references:',unknown,flush=True)
        layers=classify({k:layer(z,k,args.eps) for k in 'TB'},probes,nets)
        report['local_pad_gaps']=local_gaps(layers['T'],probes)
        print('Local gaps mm:',{k:v['mm'] for k,v in report['local_pad_gaps'].items()})
        for code in 'TB':
            groups=layers[code]
            details=dict(counts={k:len(g) for k,g in groups.items()},
                         unassigned=[dict(net=n,mm2=g.area,bounds=g.bounds)
                                     for n,g in groups['?']])
            for a,b in ['UF','U?','F?']:
                key=a+b
                details[key]=cross_distances(groups[a],groups[b])
            report['layers'][code]=details
            print(code,details['counts'],flush=True)
            for item in details['UF'][:8]:
                print(item,flush=True)
            if details['unassigned']:
                print('Unassigned area mm^2:', sum(x['mm2'] for x in details['unassigned']))
                print('Nearest to U/F:',details['U?'][:1],details['F?'][:1])
    if args.json:
        args.json.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')


    if args.minimum is not None:
        if not math.isfinite(args.minimum) or args.minimum < 0:
            parser.error('threshold must be a finite nonnegative distance')
        if unknown or any(v['unassigned'] or not v['UF'] for v in report['layers'].values()):
            raise SystemExit('cannot certify coverage: unknown reference, unassigned copper or missing domain')
        for side,info in report['layers'].items():
            gap = info['UF'][0]['mm']
            if gap < args.minimum:
                raise SystemExit(f'{side}: minimum {gap} mm below {args.minimum} mm')
            print(f'{side}: {gap} mm meets {args.minimum} mm nominal CAD requirement')


if __name__ == '__main__':
    main()
