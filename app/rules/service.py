"""The real work for rules: create, list (active, priority order), soft
delete, and the preview dry run. Every query filters by the owner
(Repo-Structure rule 9); someone else's rule answers 404.
"""

import psycopg

from app.db import get_connection
from app.engine.split import calculate_split
from app.errors import PaySplitError


def create_rule(user_id: int, rule_type: str, value: int, priority: int, destination_id: int) -> dict:
    if rule_type == "percent" and value > 10_000:
        raise PaySplitError(
            422, "PERCENT_OUT_OF_RANGE", "A percent rule cannot exceed 10000 basis points (100%)."
        )

    with get_connection() as conn, conn.cursor() as cur:
        # Ownership re-check: the destination must belong to THIS user.
        # 404, not 403 — the API doesn't confirm other people's ids exist.
        cur.execute(
            "SELECT id FROM destinations WHERE id = %s AND user_id = %s AND active",
            (destination_id, user_id),
        )
        if cur.fetchone() is None:
            raise PaySplitError(404, "NOT_FOUND", "Destination not found.")

        try:
            cur.execute(
                "INSERT INTO split_rules (user_id, destination_id, type, value, priority) "
                "VALUES (%s, %s, %s, %s, %s) "
                "RETURNING id, type, value, priority, destination_id, active",
                (user_id, destination_id, rule_type, value, priority),
            )
            rule = dict(zip(
                ["id", "type", "value", "priority", "destination_id", "active"],
                cur.fetchone(),
            ))
        except psycopg.errors.UniqueViolation:
            raise PaySplitError(
                409,
                "PRIORITY_ALREADY_IN_USE",
                "One of your active rules already uses this priority.",
            )

    rule["destination_label"] = _destination_label(user_id, destination_id)
    return rule


def list_rules(user_id: int) -> list[dict]:
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT r.id, r.type, r.value, r.priority, r.destination_id, d.label, r.active "
            "FROM split_rules r "
            "JOIN destinations d ON d.id = r.destination_id "
            "WHERE r.user_id = %s AND r.active "
            "ORDER BY r.priority",
            (user_id,),
        )
        rows = cur.fetchall()

    return [
        {
            "id": row[0],
            "type": row[1],
            "value": row[2],
            "priority": row[3],
            "destination_id": row[4],
            "destination_label": row[5],
            "active": row[6],
        }
        for row in rows
    ]


def deactivate_rule(user_id: int, rule_id: int) -> None:
    """Soft delete: active = false. History keeps pointing at the rule."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE split_rules SET active = false "
            "WHERE id = %s AND user_id = %s AND active",
            (rule_id, user_id),
        )
        if cur.rowcount == 0:
            raise PaySplitError(404, "NOT_FOUND", "Rule not found.")


def preview(user_id: int, salary: int) -> dict:
    """Dry run: the engine over this user's ACTIVE rules. Nothing moves —
    no rows written anywhere."""
    rows = _active_rules_with_destinations(user_id)

    engine_rules = [
        {"rule_id": row[0], "type": row[1], "value": row[2], "priority": row[3]}
        for row in rows
    ]
    result = calculate_split(salary, engine_rules)

    label_by_rule = {row[0]: row[4] for row in rows}
    destination_by_rule = {row[0]: row[5] for row in rows}
    allocations = [
        {
            "rule_id": allocation["rule_id"],
            "destination_id": destination_by_rule[allocation["rule_id"]],
            "destination_label": label_by_rule[allocation["rule_id"]],
            "amount": allocation["amount"],
            "status": allocation["status"],
        }
        for allocation in result["allocations"]
    ]
    return {"allocations": allocations, "leftover": result["leftover"]}


def _active_rules_with_destinations(user_id: int) -> list[tuple]:
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT r.id, r.type, r.value, r.priority, d.label, d.id "
            "FROM split_rules r "
            "JOIN destinations d ON d.id = r.destination_id "
            "WHERE r.user_id = %s AND r.active "
            "ORDER BY r.priority",
            (user_id,),
        )
        return cur.fetchall()


def _destination_label(user_id: int, destination_id: int) -> str:
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT label FROM destinations WHERE id = %s AND user_id = %s",
            (destination_id, user_id),
        )
        return cur.fetchone()[0]
