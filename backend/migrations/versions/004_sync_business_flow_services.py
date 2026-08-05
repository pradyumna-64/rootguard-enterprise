"""Sync Business Flow Services Data Migration

Revision ID: 004_sync_business_flow_services
Revises: 003_telemetry_foundation
Create Date: 2026-08-05 00:18:00.000000

"""
import json
import uuid
from datetime import datetime, timezone
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.sql import text

revision: str = '004_sync_business_flow_services'
down_revision: Union[str, None] = '003_telemetry_foundation'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    scanned_flows = 0
    services_created = 0
    services_skipped = 0
    nodes_updated = 0
    errors = 0

    try:
        # 1. Fetch all business flows
        flows = conn.execute(text("SELECT id, environment_id, graph_layout_json FROM business_flows")).fetchall()

        for flow in flows:
            scanned_flows += 1
            flow_id, env_id, graph_layout_raw = flow[0], flow[1], flow[2]

            if not graph_layout_raw:
                continue

            if isinstance(graph_layout_raw, str):
                graph_layout = json.loads(graph_layout_raw)
            else:
                graph_layout = graph_layout_raw

            if not isinstance(graph_layout, dict) or not graph_layout.get("nodes"):
                continue

            # Fetch existing services for this environment
            existing_services_rows = conn.execute(
                text("SELECT id, name FROM services WHERE environment_id = :env_id"),
                {"env_id": env_id}
            ).fetchall()
            existing_services = {row[1]: str(row[0]) for row in existing_services_rows}

            layout_modified = False
            for node in graph_layout["nodes"]:
                node_name = node.get("name")
                if not node_name:
                    continue

                if node_name not in existing_services:
                    svc_id = str(uuid.uuid4())
                    now = datetime.now(timezone.utc)
                    conn.execute(
                        text("""
                            INSERT INTO services (id, environment_id, name, service_type, criticality, health_status, endpoint_url, metadata_json, created_at, updated_at)
                            VALUES (:id, :env_id, :name, :type, :criticality, :health, :endpoint, :meta, :created_at, :updated_at)
                        """),
                        {
                            "id": svc_id,
                            "env_id": env_id,
                            "name": node_name,
                            "type": node.get("service_type", "MICROSERVICE"),
                            "criticality": node.get("criticality", "MEDIUM"),
                            "health": node.get("health_status", "HEALTHY"),
                            "endpoint": node.get("endpoint_url"),
                            "meta": json.dumps({}),
                            "created_at": now,
                            "updated_at": now,
                        }
                    )
                    existing_services[node_name] = svc_id
                    services_created += 1
                else:
                    services_skipped += 1

                svc_id = existing_services[node_name]
                if node.get("service_id") != svc_id:
                    node["service_id"] = svc_id
                    nodes_updated += 1
                    layout_modified = True

            if layout_modified:
                conn.execute(
                    text("UPDATE business_flows SET graph_layout_json = :layout WHERE id = :flow_id"),
                    {"layout": json.dumps(graph_layout), "flow_id": flow_id}
                )

        print("\n==================================================")
        print("ALEMBIC DATA MIGRATION 004 SUMMARY")
        print("==================================================")
        print(f"Business Flows Scanned:            {scanned_flows}")
        print(f"Services Created:                  {services_created}")
        print(f"Services Skipped (Already Existed): {services_skipped}")
        print(f"Graph Nodes Updated:               {nodes_updated}")
        print(f"Errors:                            {errors}")
        print("==================================================\n")

    except Exception as e:
        print(f"ALEMBIC MIGRATION 004 FAILED: {e}")
        raise e


def downgrade() -> None:
    pass
