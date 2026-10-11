"""Dedicated Redis Stream delivery. Research tables remain the source of truth."""

from ..domain.research_evidence import identifier, require


class RedisResearchTransport:
    def __init__(self, client, *, namespace="r4:research", group="r4-workers"):
        identifier(namespace, "namespace")
        identifier(group, "group")
        require(namespace.startswith("r4:"), "invalid_request", "Research needs a dedicated queue namespace")
        self.client, self.stream, self.group = client, namespace + ":dispatch", group

    def enqueue(self, run_id, *, message_id):
        identifier(run_id, "run_id")
        identifier(message_id, "message_id")
        # Do not trim unacknowledged entries; cleanup requires a retention policy.
        return self.client.xadd(self.stream, {"run_id": run_id, "message_id": message_id})

    def ensure_group(self):
        from redis.exceptions import ResponseError
        try:
            self.client.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def receive(self, consumer, *, reclaim_idle_ms=30000):
        identifier(consumer, "consumer")
        require(type(reclaim_idle_ms) is int and reclaim_idle_ms >= 1, "invalid_request", "Invalid reclaim interval")
        self.ensure_group()
        reclaimed = self.client.xautoclaim(self.stream, self.group, consumer, reclaim_idle_ms, "0-0", count=1)
        if reclaimed[1]:
            return reclaimed[1][0]
        batches = self.client.xreadgroup(self.group, consumer, {self.stream: ">"}, count=1)
        return batches[0][1][0] if batches else None

    def acknowledge(self, entry_id):
        return self.client.xack(self.stream, self.group, entry_id)
