"""The top-level saved document: one AFDX network design."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field, model_validator

from ..domain.naming import sanitize_ned_identifier, sanitize_path_segment
from .settings import GeneralSettings
from .topology import TopologyEdge, TopologyNode
from .virtual_link import VirtualLink

SCHEMA_VERSION = 1


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Project(BaseModel):
    schema_version: int = SCHEMA_VERSION
    id: str
    # Raw, as typed by the user -- may contain spaces, hyphens, anything.
    name: str
    nodes: list[TopologyNode] = Field(default_factory=list)
    edges: list[TopologyEdge] = Field(default_factory=list)
    virtual_links: list[VirtualLink] = Field(default_factory=list)
    general_settings: GeneralSettings = Field(default_factory=GeneralSettings)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)

    @model_validator(mode="after")
    def sync_ptp_links(self):
        """Rebuild reserved links from the same ordering used by codegen/wiring.py."""
        previous = {vl.source_node_id: vl for vl in self.virtual_links if vl.is_ptp}
        self.virtual_links = [vl for vl in self.virtual_links if not vl.is_ptp]
        settings = self.general_settings
        if not settings.ptp_enabled:
            return self
        nodes = sorted((n for n in self.nodes if n.kind == "end_system"), key=lambda n: n.id)
        ids = [n.id for n in nodes]
        if settings.ptp_master_node_id not in ids:
            settings.ptp_master_node_id = ids[0] if ids else None
        master = settings.ptp_master_node_id
        for index, node in enumerate(nodes):
            destinations = [i for i in ids if i != master] if node.id == master else [master]
            if not destinations:
                continue
            old = previous.get(node.id)
            size = max(64, 19 + 4 * len(nodes)) if node.id == master else 64
            bits = (size + 20) * 8
            self.virtual_links.append(VirtualLink(
                id=f"ptp:{node.id}", is_ptp=True, hex_vl_id=f"0x{0x1400 + index:X}",
                label=f"PTP {node.label or node.id}", frame_bytes=size,
                source_node_id=node.id, destination_node_ids=destinations,
                bag_s=.001, offset_s=(old.offset_s or 0) if old else 0,
                period_s=old.effective_period_s if old else .128,
                rho_bps=bits / .001, sigma_bits=2 * bits,
            ))
        return self

    @property
    def ned_network_name(self) -> str:
        """The NED `network` type name, and the .ned/.ini filename stem."""
        return sanitize_ned_identifier(self.name)

    @property
    def output_dir_name(self) -> str:
        return sanitize_path_segment(self.name)

    @property
    def ini_config_name(self) -> str:
        """The [Config Name] alias in the generated INI, selected via -c."""
        return self.ned_network_name

    def node_by_id(self, node_id: str) -> TopologyNode | None:
        return next((n for n in self.nodes if n.id == node_id), None)

    def edge_by_id(self, edge_id: str) -> TopologyEdge | None:
        return next((e for e in self.edges if e.id == edge_id), None)

    def touch(self) -> None:
        self.updated_at = _utcnow()
