"""Pure portable scheduling advice; never claims or dispatches.

The external Ledger is the sole owner of claims, locks and terminal acceptance.
This module has no network, database, credential store or provider imports.
"""
from dataclasses import dataclass
import re
from typing import Mapping

QUEUED = 'queued'
ACTIVE = frozenset(('claimed', 'started', 'unknown', 'received'))
TERMINAL = frozenset(('accepted', 'failed', 'canceled', 'no-send'))
STATES = ACTIVE | TERMINAL | {QUEUED}


class ScheduleError(ValueError):
    """Invalid contracts fail before any transport."""


def label(v):
    if not isinstance(v, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,96}', v):
        raise ScheduleError('invalid_identifier')
    return v


def labels(values):
    if not isinstance(values, tuple):
        raise ScheduleError('expected_identifier_tuple')
    for x in values:
        label(x)
    if len(set(values)) != len(values):
        raise ScheduleError('duplicate_identifier')
    return values


@dataclass(frozen=True)
class Task:
    key: str
    kind: str
    priority: int
    resources: tuple[str, ...]
    after: tuple[str, ...] = ()

    def __post_init__(self):
        label(self.key)
        label(self.kind)
        labels(self.resources)
        if any(x.startswith("seat:") for x in self.resources):
            raise ScheduleError("reserved_seat_namespace")
        labels(self.after)
        if type(self.priority) is not int or self.key in self.after:
            raise ScheduleError('invalid_task_priority_or_dependency')


@dataclass(frozen=True)
class Seat:
    name: str
    adapter: str
    capabilities: tuple[str, ...]
    resources: tuple[str, ...] = ()

    def __post_init__(self):
        label(self.name)
        label(self.adapter)
        labels(self.capabilities)
        labels(self.resources)
        if any(x.startswith("seat:") for x in self.resources):
            raise ScheduleError("reserved_seat_namespace")
        label("seat:"+self.name)


@dataclass(frozen=True)
class Grant:
    """A caller-reviewed exact route, not a credential or proof of authority."""
    task: str
    seat: str
    adapter: str
    approved: bool

    def __post_init__(self):
        for v in (self.task, self.seat, self.adapter):
            label(v)
        if type(self.approved) is not bool:
            raise ScheduleError('invalid_grant')


@dataclass(frozen=True)
class Assignment:
    task: str
    seat: str
    adapter: str
    resources: tuple[str, ...]

    def __post_init__(self):
        for v in (self.task, self.seat, self.adapter):
            label(v)
        labels(self.resources)
        if 'seat:' + self.seat not in self.resources:
            raise ScheduleError('assignment_missing_seat_lock')


@dataclass(frozen=True)
class Plan:
    assignments: tuple[Assignment, ...]
    blocked: Mapping[str, str]


def schedule(tasks, seats, states, locks, grants):
    """Pure deterministic advisory selection; an atomic Ledger claim is mandatory.

    states: trusted Ledger snapshot for each listed task.
    locks: resource -> task key (from an authoritative caller snapshot).
    grants: exact permission decisions; conflicting decisions fail closed.
    Unknown/received work retains observed locks and is never selected.
    """
    tasks, seats, grants = tuple(tasks), tuple(seats), tuple(grants)
    by_key = {t.key: t for t in tasks}
    by_seat = {s.name: s for s in seats}
    if len(by_key) != len(tasks) or len(by_seat) != len(seats):
        raise ScheduleError('duplicate_task_or_seat')
    if set(states) != set(by_key) or any(v not in STATES for v in states.values()):
        raise ScheduleError('incomplete_or_invalid_ledger_snapshot')
    for name, owner in locks.items():
        label(name)
        if owner not in states or states[owner] not in ACTIVE:
            raise ScheduleError('invalid_resource_lock_owner')
    # Every active task's declared resources must still be locked. Extra locks
    # (seat/resources selected at admission) are permitted.
    for t in tasks:
        if states[t.key] in ACTIVE:
            owned = {x for x, owner in locks.items() if owner == t.key}
            occupied = [s for s in seats if 'seat:' + s.name in owned]
            if (any(x not in owned for x in t.resources) or len(occupied) != 1
                    or any(x not in owned for x in occupied[0].resources)):
                raise ScheduleError('active_task_lock_snapshot_incomplete')
        if any(x not in by_key for x in t.after):
            raise ScheduleError('missing_dependency')
    # Kahn traversal avoids recursion and rejects unsatisfiable cycles.
    indegree = {t.key: len(t.after) for t in tasks}
    followers = {k: [] for k in by_key}
    for t in tasks:
        for parent in t.after:
            followers[parent].append(t.key)
    ready = [k for k, n in indegree.items() if not n]
    count = 0
    while ready:
        k = ready.pop()
        count += 1
        for nxt in followers[k]:
            indegree[nxt] -= 1
            if not indegree[nxt]:
                ready.append(nxt)
    if count != len(tasks):
        raise ScheduleError('dependency_cycle')
    decisions = {}
    for g in grants:
        if g.task not in by_key or g.seat not in by_seat or by_seat[g.seat].adapter != g.adapter:
            raise ScheduleError('grant_route_not_registered')
        key = (g.task, g.seat, g.adapter)
        if key in decisions and decisions[key] is not g.approved:
            raise ScheduleError('conflicting_grants')
        decisions[key] = g.approved
    reserved = set(locks)
    selected, blocked = [], {}
    for t in sorted(tasks, key=lambda t: (-t.priority, t.key)):
        if states[t.key] != QUEUED:
            blocked[t.key] = 'not_queued'
            continue
        if any(states[d] != 'accepted' for d in t.after):
            blocked[t.key] = 'dependency_not_accepted'
            continue
        routes = [(s, tuple(sorted(set(t.resources) | set(s.resources) | {'seat:' + s.name})))
                  for s in sorted(seats, key=lambda s: s.name)
                  if t.kind in s.capabilities and decisions.get((t.key, s.name, s.adapter)) is True]
        if not routes:
            blocked[t.key] = 'no_authorized_capable_route'
            continue
        for s, resources in routes:
            if not reserved.intersection(resources):
                selected.append(Assignment(t.key, s.name, s.adapter, resources))
                reserved.update(resources)
                break
        else:
            blocked[t.key] = 'resource_conflict'
    return Plan(tuple(selected), blocked)


def fixture_plan(data):
    """JSON-friendly caller snapshot. No ledger or provider writes."""
    if not isinstance(data, dict) or set(data) != {'tasks','seats','states','locks','grants'}:
        raise ScheduleError('invalid_snapshot_shape')
    def objects(rows, cls, required, optional=()):
        if not isinstance(rows, list) or len(rows)>1000:
            raise ScheduleError('invalid_snapshot_rows')
        result=[]
        for row in rows:
            if not isinstance(row,dict) or not set(required)<=set(row)<=set(required)|set(optional):
                raise ScheduleError('invalid_snapshot_fields')
            args=dict(row)
            for name in {'resources','after','capabilities'} & set(args):
                if not isinstance(args[name],list):raise ScheduleError('invalid_identifier_list')
                args[name]=tuple(args[name])
            result.append(cls(**args))
        return result
    if not all(isinstance(data[k],dict) for k in ('states','locks')):
        raise ScheduleError('invalid_snapshot_mapping')
    t=objects(data['tasks'],Task,('key','kind','priority','resources'),('after',))
    s=objects(data['seats'],Seat,('name','adapter','capabilities'),('resources',))
    g=objects(data['grants'],Grant,('task','seat','adapter','approved'))
    return schedule(t,s,data['states'],data['locks'],g)


def main():
    """Bounded stdin-only advisory CLI; never dispatches or mutates."""
    import json
    import sys
    from dataclasses import asdict
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise ScheduleError('duplicate_json_member')
            result[key]=value
        return result
    try:
        raw=sys.stdin.buffer.read(65537)
        if not raw or len(raw)>65536:raise ScheduleError('invalid_snapshot_size')
        data=json.loads(raw.decode('utf-8'),object_pairs_hook=unique)
        plan=fixture_plan(data)
        output={'status':'PLAN_ONLY','assignments':[asdict(a) for a in plan.assignments],
                'blocked':dict(plan.blocked),'dispatch':False}
    except (ScheduleError,ValueError,TypeError,RecursionError):
        print('{"status":"BLOCKED","reason":"invalid_or_incomplete_snapshot","dispatch":false}')
        return 2
    print(json.dumps(output,ensure_ascii=True,sort_keys=True))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
