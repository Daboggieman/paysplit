# this engine should carry no import, if u feel this carry an import, then that signals that that logic belongs somewhere else

# this file is pure math and therefore can be tested without any app, docker or postgres etc.

#Rules for calculating split

def calculate_split(salary: int, rules: list[dict]) -> dict:
    
    sorted_rules = sorted(rules, key=lambda rule: rule["priority"])

    remaining_credit = salary
    allocations = []

    for rule in sorted_rules:
        if rule["type"] == "percent":
            amount = salary * rule["value"] // 10000
        elif rule["type"] == "fixed":
            amount = rule["value"]
        else:
            raise ValueError(f"Invalid rule type: {rule["type"]}")
        
        if 0 < amount <= remaining_credit:
            allocations.append({
                "rule_id": rule["rule_id"],
                "amount": amount,
                "status": "funded"
            })
            remaining_credit = remaining_credit - amount

        else:
            allocations.append({
                "rule_id": rule["rule_id"],
                "amount": 0,
                "status": "skipped"
            })

    leftover = remaining_credit

    return {"allocations": allocations, "leftover": leftover}