---
name: event-driven-patterns
description: >
  Foundational event-driven architecture patterns for real-time data systems.
  Use when designing async pipelines, real-time updates, cache invalidation,
  alert/notification propagation, or migrating from polling to push. Covers
  event bus, pub/sub, CQRS, event sourcing, backpressure, and delivery
  guarantees. Language/framework agnostic — guides architectural direction,
  not implementation specifics.
---

# Event-Driven Architecture Patterns

## When to apply this skill

Use this skill when:
- Designing or refactoring a system that processes data changes in real time
- Migrating from polling/cron to push-based architecture
- Adding WebSocket/SSE real-time updates to an existing API
- Designing cache invalidation that isn't time-based guesswork
- Building alert/notification pipelines (shipment updates, monitoring, etc.)
- Deciding between sync request/response and async event flows
- Reviewing architecture for temporal coupling or hidden bottlenecks

Do NOT use when:
- Building simple CRUD with no time-sensitivity
- The system has < 3 moving parts and no real-time requirements

---

## Core Principles

### 1. Events are facts, not commands

An event records **something that happened** — immutable, past tense.
A command requests **something to happen** — imperative, future tense.

```
Event:   OrderPlaced { order_id: "ord-42", total: 18.99, at: "2026-05-19T14:30:00Z" }
Command: ReserveStock { order_id: "ord-42" }
```

**Rule:** Producers emit events without knowing who consumes them. This is
the foundation of loose coupling. If a producer needs to know its consumers,
it's sending commands disguised as events.

### 2. Temporal decoupling over spatial decoupling

The biggest win of event-driven isn't "microservices talk via queues" — it's
**the producer and consumer don't need to be alive at the same time.**

Implications:
- An importer can finish and exit; consumers process results later
- A frontend can reconnect and catch up on missed events
- A batch job can publish 500 events; consumers process at their own pace

### 3. Smart endpoints, dumb pipes

The event bus/broker is a transport — it routes and delivers. Business logic
belongs in producers and consumers, not in the middleware. Don't put filtering,
transformation, or orchestration in the broker config.

---

## Architectural Patterns

### Pattern A: Event Bus (in-process)

**When:** Single-process app that needs internal decoupling without external
infrastructure. Components react to state changes without direct imports.

```
┌─────────────┐     publish      ┌───────────┐     subscribe     ┌──────────────┐
│  Orders     │ ──────────────► │ Event Bus │ ──────────────►  │  Cache       │
│  (producer) │   OrderPlaced   │ (in-proc) │   OrderPlaced    │  Invalidator │
└─────────────┘                 └───────────┘ ──────────────►  └──────────────┘
                                              │  OrderPlaced    ┌──────────────┐
                                              └──────────────►  │  Notifier    │
                                                                │              │
                                                                └──────────────┘
```

**Key decisions:**
- Sync dispatch (all handlers run before publish returns) vs async dispatch
  (handlers run in background tasks). Sync is simpler to debug; async is
  needed when handlers are slow (webhook calls, ML inference).
- Error isolation: one handler failing must NOT prevent other handlers from
  running. Catch exceptions per handler, log, and continue.

**Anti-pattern:** God event bus where everything publishes and subscribes to
everything. Keep event types narrow and domain-specific.

### Pattern B: Pub/Sub (cross-process)

**When:** Multiple processes/services need to react to the same events.
Consumers can be added without modifying the producer.

**Broker options by complexity:**
1. **Redis Pub/Sub** — zero persistence, fire-and-forget. Good for: live
   presence/typing indicators where missing one is acceptable.
2. **Redis Streams** — persistent, consumer groups, replay. Good for:
   shipment events that must survive restarts.
3. **PostgreSQL LISTEN/NOTIFY** — if you already have Postgres. Good for:
   simple cross-process signaling without new infrastructure.
4. **Full broker (RabbitMQ, Kafka)** — when you need delivery guarantees,
   ordering, partitioning. Don't reach for this first.

**Decision framework:** Start with the simplest option that satisfies your
delivery guarantee requirement (see Section below). You can always upgrade
the transport without changing producer/consumer logic if events are
well-defined.

### Pattern C: CQRS (Command Query Responsibility Segregation)

**When:** Read patterns and write patterns have fundamentally different
shapes, frequencies, or performance requirements.

```
WRITE SIDE                           READ SIDE
┌──────────┐    events     ┌──────────────────┐    optimized     ┌──────────┐
│ Commands │ ───────────► │ Event Store /    │ ──────────────► │ Read     │
│ (writes) │              │ Domain Model     │   projections    │ Models   │
└──────────┘              └──────────────────┘                  └──────────┘
                                                                     │
                                                                     ▼
                                                                 ┌──────────┐
                                                                 │ API /    │
                                                                 │ Frontend │
                                                                 └──────────┘
```

**Orders/reporting example:**
- Write side: accept orders, validate, store order state
- Read side: dashboard API returns pre-computed order summaries (no re-calculation)
- Events bridge the two: `OrderPlaced` triggers read-model update

**Rule of thumb:** If your API handler calls the same heavy computation that
your batch job already ran, you need CQRS. Compute once (write side), serve
fast (read side), connect with events.

### Pattern D: Event Sourcing

**When:** You need full audit trail, time-travel, or replay capability.
Not always needed — adds complexity. Evaluate honestly.

**Good fit:** Order/fulfillment log, account state changes, compliance audit.
**Bad fit:** Caching layer, session management, UI preferences.

**Core idea:** Instead of storing current state, store the sequence of events
that produced it. Current state = replay all events (or use snapshots).

---

## Real-Time Push Patterns

### SSE (Server-Sent Events)

**When:** Server pushes updates to browser. Unidirectional. Auto-reconnect
built into browser API. Works through proxies/CDNs.

**Best for:** Shipment tracking feeds, job progress, notifications.

**Architecture:**
```
Backend                              Frontend
┌──────────────┐   SSE stream      ┌──────────────┐
│ GET /stream  │ ──────────────►  │ EventSource  │
│              │  data: {...}      │ onmessage()  │
│              │  data: {...}      │              │
└──────────────┘                   └──────────────┘
```

**Key implementation rules:**
1. Include `Last-Event-ID` support so clients can resume after disconnect
2. Send heartbeat comments (`: keepalive\n\n`) every 15-30s to detect dead
   connections through proxies
3. Use event types to let clients filter: `event: shipment\n`, `event: notification\n`
4. Never accumulate all events in server memory — stream and forget

### WebSocket

**When:** Bidirectional communication needed. Client sends commands AND
receives events on same connection.

**Best for:** Interactive order-entry UI, chat, collaborative editing.

**vs SSE:** If the client only listens — use SSE (simpler, auto-reconnect,
works with HTTP/2). If the client also sends — use WebSocket.

### Replacing polling with push (migration path)

Polling isn't always wrong — it's wrong when latency matters and you're
paying for empty responses. Migration approach:

1. **Keep the polling endpoint** — it becomes the fallback
2. **Add SSE/WebSocket** for real-time — new clients use push
3. **Backend change:** instead of "compute on request", compute on event
   and push the result
4. **Frontend change:** subscribe on mount, fall back to polling on
   connection failure

---

## Cache Invalidation Patterns

Cache invalidation is an event-driven problem. "When does stale data become
fresh?" = "What event triggers recomputation?"

### Pattern: Event-driven invalidation

```
DataChanged event  ──►  Invalidate cache key  ──►  Next read triggers recompute
```

Better than TTL-based expiry because:
- No stale window (data is fresh immediately after the event)
- No wasted recomputation (cache only rebuilds when data actually changed)
- No guessing TTL values (30s? 5min? 1h? — all wrong sometimes)

### Pattern: Write-through projection

```
DataChanged event  ──►  Recompute + write to cache  ──►  Reads always hit cache
```

Better than invalidation when:
- Reads vastly outnumber writes
- Recomputation is expensive but writes are rare
- You need guaranteed read latency (no cache-miss penalty)

### Hybrid approach

Use TTL as a **safety net** (catch bugs where events don't fire), not as the
**primary mechanism**. TTL = 1 hour as backstop + event-driven invalidation
for immediate freshness.

---

## Delivery Guarantees

Choose explicitly — don't discover your guarantee by accident in production.

| Guarantee | Meaning | Use when |
|-----------|---------|----------|
| At-most-once | Fire and forget. May lose events. | Presence/location pings (missing one is fine) |
| At-least-once | Retry until ACK. May duplicate. | Shipment updates, notifications (idempotent handlers) |
| Exactly-once | Deduplicate + transactional. Complex. | Payments, order state mutations |

**Rule:** At-least-once + idempotent handlers covers 90% of cases. Design
handlers to be safe to call twice with the same event (use event ID for
deduplication).

---

## Backpressure

**The problem:** Producer emits events faster than consumer can process.
Queue grows unbounded → memory exhaustion → crash.

**Solutions (pick one):**

1. **Bounded buffer + drop:** Fixed-size queue, drop oldest or newest when
   full. Good for location pings (latest position is what matters).
2. **Rate limiting on producer:** Throttle emission. Good when producer
   controls the pace (internal importers).
3. **Consumer pull:** Consumer requests next batch when ready (like Redis
   Streams XREADGROUP with COUNT). Good for batch processing.
4. **Load shedding:** Shed low-priority events under pressure. Keep alerts,
   drop analytics.

**Anti-pattern:** Unbounded in-memory queue. It works until it doesn't, and
when it fails, it fails catastrophically.

---

## Event Design Checklist

When defining a new event type, verify:

1. **Named in past tense?** `ShipmentDispatched`, not `DispatchShipment`
2. **Self-contained?** Consumer can act on it without fetching more data?
   (Include essential data in payload, not just an ID that requires a lookup)
3. **Versioned?** Can you add fields without breaking existing consumers?
   (Additive-only schema evolution)
4. **Has correlation ID?** Can you trace a chain of events back to the
   original trigger?
5. **Has timestamp?** ISO 8601 UTC. Not "server local time."
6. **Idempotency key?** Unique event ID so consumers can deduplicate.
7. **Bounded payload?** No 10MB blobs in events. Large data → store
   externally, reference by URI in event.

---

## Decision Framework

Use this when choosing between architectural approaches:

```
Q: Does data change need to reach other components?
├─ No  → Direct function call is fine. Stop here.
├─ Yes, same process?
│  ├─ Yes → Pattern A: In-process event bus
│  └─ No  → Pattern B: Pub/Sub
│
Q: Do reads and writes have different performance profiles?
├─ No  → Standard request/response
├─ Yes → Pattern C: CQRS
│
Q: Do you need full history / audit / replay?
├─ No  → Store current state
├─ Yes → Pattern D: Event Sourcing
│
Q: Does the client need real-time updates?
├─ No  → REST polling is fine
├─ Yes, server→client only?
│  ├─ Yes → SSE
│  └─ No  → WebSocket
│
Q: What happens if an event is lost?
├─ Nothing important → At-most-once (fire & forget)
├─ Retry is safe    → At-least-once (make handlers idempotent)
├─ Money moves      → Exactly-once (transactional outbox)
```

---

## Anti-Patterns to Flag

When reviewing code or architecture, flag these:

1. **Polling what you own.** If you control both the writer and the reader,
   don't poll — emit an event when data changes.

2. **Synchronous event chains.** Service A → event → Service B → event →
   Service C, all blocking. This is a distributed monolith with extra latency.

3. **Event as database.** Putting the entire entity in every event "just in
   case." Events should carry what changed and why, not replicate the DB.

4. **Missing dead letter queue.** Events that fail processing disappear
   silently. Always have a DLQ or retry mechanism with visibility.

5. **Time-coupled consumers.** Consumer assumes events arrive within N
   seconds. Networks have delays; design for late arrival.

6. **Implicit ordering dependency.** Consumer assumes events arrive in
   order without using sequence numbers or timestamps to verify.

7. **Dual writes.** Writing to the database AND publishing an event without
   a transaction. If either fails, your system is inconsistent. Use
   transactional outbox pattern or event-first architecture.
