import os

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432  /paysplit"
)

JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")

SIMULATION_ENABLED = os.getenv("SIMULATION_ENABLED", "false").lower() == "true"

PAYMENTS_FAIL_RATE = float(os.getenv("PAYMENTS_FAIL_RATE", "0"))