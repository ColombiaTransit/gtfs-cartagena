"""Offline-only VehiclePositions feasibility model; no upstream fetch or publication.
Use only synthetic/authorized observations. A fix timestamp must be supplied by an
authoritative source. Retrieval time is never substituted for it.
"""
import collections
import dataclasses
import math

MAX_AGE=90
MAX_SAME_FIX_DISTANCE=20.0  # exploratory threshold, not calibrated for Transcaribe

@dataclasses.dataclass(frozen=True)
class Observation:
    vehicle_id: str
    vehicle_code: str
    route_id: str
    shape_id: str
    lat: float
    lon: float
    received_at: int
    fix_at: int | None

def distance(a,b):
    la,lb=map(math.radians,(a.lat,b.lat))
    d=math.radians(b.lon-a.lon)
    h=math.sin((la-lb)/2)**2+math.cos(la)*math.cos(lb)*math.sin(d/2)**2
    return 6371000*2*math.asin(math.sqrt(min(1,h)))

def reduce_positions(observations, generated_at, variants):
    """Deduplicate by source vehicle ID after conservative integrity gates.
    Returns in-memory observations and aggregate reasons; not a trip matcher.
    """
    reasons=collections.Counter()
    groups=collections.defaultdict(list)
    by_code=collections.defaultdict(set)
    for o in observations:
        if not isinstance(o.vehicle_id,str) or not o.vehicle_id.strip() or not isinstance(o.vehicle_code,str) or not o.vehicle_code.strip():
            reasons["missing_identity"]+=1
            continue
        if not isinstance(o.received_at,int) or isinstance(o.received_at,bool) or not 0<=generated_at-o.received_at<=MAX_AGE:
            reasons["invalid_or_stale_receipt"]+=1
            continue
        if o.fix_at is None:
            reasons["missing_authoritative_fix_time"]+=1
            continue
        if not isinstance(o.fix_at,int) or isinstance(o.fix_at,bool) or not 0<=generated_at-o.fix_at<=MAX_AGE or o.fix_at>o.received_at:
            reasons["invalid_or_stale_fix"]+=1
            continue
        if (o.route_id,o.shape_id) not in variants:
            reasons["unknown_route_variant"]+=1
            continue
        if not (isinstance(o.lat,(float,int)) and not isinstance(o.lat,bool) and isinstance(o.lon,(float,int)) and not isinstance(o.lon,bool) and math.isfinite(o.lat) and math.isfinite(o.lon) and 9.8<o.lat<10.7 and -75.9<o.lon<-75.1):
            reasons["invalid_coordinate"]+=1
            continue
        groups[o.vehicle_id].append(o)
        by_code[o.vehicle_code].add(o.vehicle_id)
    chosen=[]
    for vid,rows in sorted(groups.items()):
        codes={o.vehicle_code for o in rows}
        if len(codes)!=1 or any(len(by_code[c])>1 for c in codes):
            reasons["identity_conflict_vehicles"]+=1
            continue
        if len({(o.route_id,o.shape_id) for o in rows})!=1:
            reasons["variant_conflict_vehicles"]+=1
            continue
        latest=max(o.fix_at for o in rows)
        same=[o for o in rows if o.fix_at==latest]
        if any(distance(a,b)>MAX_SAME_FIX_DISTANCE for i,a in enumerate(same) for b in same[i+1:]):
            reasons["same_fix_position_conflict_vehicles"]+=1
            continue
        # Receipt time is used only to break ties between identical source-fix times.
        chosen.append(max(same,key=lambda o:(o.received_at,o.lat,o.lon)))
        reasons["deduplicated_rows"]+=len(rows)-1
    reasons["vehicles_accepted"]=len(chosen)
    return chosen,dict(reasons)

def serialize_prototype(accepted, generated_at):
    """Generate an offline GTFS-RT protobuf, no network/serving.
    Caller must provide validated fresh observations from reduce_positions.
    Deliberately omit trip, stop/status, speed and bearing: not established.
    """
    from google.transit import gtfs_realtime_pb2 as pb
    feed=pb.FeedMessage()
    feed.header.gtfs_realtime_version="2.0"
    feed.header.incrementality=pb.FeedHeader.FULL_DATASET
    feed.header.timestamp=generated_at
    if not accepted:
        raise ValueError("No verified fresh positions; withhold feed rather than indicate a healthy empty fleet")
    seen=set()
    for o in accepted:
        if o.vehicle_id in seen or o.fix_at is None or not 0<=generated_at-o.fix_at<=MAX_AGE:
            raise ValueError("Unvalidated or duplicate observation")
        seen.add(o.vehicle_id)
        e=feed.entity.add()
        e.id="vehicle:"+o.vehicle_id
        e.vehicle.vehicle.id=o.vehicle_id
        e.vehicle.vehicle.label=o.vehicle_code
        e.vehicle.position.latitude=o.lat
        e.vehicle.position.longitude=o.lon
        e.vehicle.timestamp=o.fix_at
    if not feed.IsInitialized():
        raise ValueError("Invalid protobuf")
    return feed.SerializeToString()


def build_prototype(observations, generated_at, variants):
    """Run all research integrity gates before protobuf serialization."""
    accepted, reasons=reduce_positions(observations, generated_at, variants)
    return serialize_prototype(accepted, generated_at), reasons
