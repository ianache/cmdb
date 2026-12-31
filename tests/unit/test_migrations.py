"""A published migration is never edited: change the schema with a new revision."""
import hashlib
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[2]

# Add one line per new revision. Never change an existing one.
RELEASED = {
    "db/migrations/V1__init_cmdb_traceability.sql": "62a3063f820fb757ba64840f968c432fc26b58f507142357f173bff070db517e",
    "db/alembic/versions/0001_init_cmdb_traceability.py": "4000a5bb4b05bd9dde5c0265f53bc5576c1893bcbce7bd5addb8600174785925",
    "db/alembic/versions/0002_ci_type_active_flag.py": "4f75ba42af10fbd97b282219859e3544f1f8d7fc53b3870914ad9fc59a135bc3",
    "db/alembic/versions/0003_dag_lock.py": "e15a6cd94ed8a65b6d2ab361c2f75fc96dfe04b7992dfc4438072ec7a0a68068",
    "db/alembic/versions/0004_case_sensitive_idempotency_key.py": "135907c4234d88c736135038d2997855198dde9823eaab827ffdb9c5db1454ba",
    "db/alembic/versions/0005_audit_event.py": "22666fe8da90d02c92e90aecdc0679c297f89d298b7ef88ea94c00bdf4a25eea",
    "db/alembic/versions/0006_ci_lifecycle.py": "ffc3a53d4936ec7344cf9cfab0b022fbc72baa3027d2cfae74368bb64da7f522",
    "db/alembic/versions/0007_ci_attributes.py": "3312aeb516026d929e1073e28dbf0ca76d6a7c12b68f8dbc77f18774f4f84088",
    "db/alembic/versions/0008_responsibility.py": "9e38161031ab1ced10473a6af3297bd71bffa99ca3ad043faabc6128cf6fd5e2",
    "db/alembic/versions/0009_rel_role_allowed_type.py": "7305bf0d84ac9939b971858e0fea3976b56b8ae6a4d0fa28f9163b18067c45ff",
    "db/alembic/versions/0010_impact_direction.py": "4d3974ae4d5100786ba7b4ed3012f3dccc70d9f0c9a51252af323729eee0cfe0",
    "db/alembic/versions/0011_service_model.py": "9b3adfb2721c3e5080546ee5db4fb0b115249c3f1bdb410192e3da68da727a4d",
    "db/alembic/versions/0012_service_offering.py": "66ea7bed5853c0c04ae39b71f10d84051bfdfc5f173ee112c906b6b93dff6c20",
    "db/alembic/versions/0013_change_reference.py": "80dcac2b9250577850646349f3c63efd884e4fd07bc2d7a7e2f51328f01af773",
    "db/alembic/versions/0014_topology_validity.py": "a02f90d359beaa78122c8741886f21a2afee579d77a9b6980c4d373362135292",
    "db/alembic/versions/0015_sources.py": "3171c2ea1cb6d98e7f84fa9b647d04b7e12c018add52fd86d24404cb63732529",
    "db/alembic/versions/0016_verification.py": "c386fda8d03b30481ab92257da600bc75422f1ac93f9d84c825848b7ce3eaeb3",
    "db/alembic/versions/0017_baseline.py": "218cf56728daa6d65a41249ebb40da3636011aa4f57aec65b1a753a830cb2f62",
    "db/alembic/versions/0018_agreement.py": "41795ff8bec430fa2f2a222a54b3d02d2453770ff3626df50bd43e32231cbd8e",
    "db/alembic/versions/0019_information_asset.py": "97945d0bd6a5d77c060702bb5c03570c729a86a622d2cedae2a76d60ac762061",
    "db/alembic/versions/0020_finding.py": "4a6e4f91727da9867587afde5b01d1fd01ec1fab142ec8362ef569ada87526ba",
}


def test_released_migrations_are_unchanged():
    files = [*ROOT.glob("db/migrations/*.sql"), *ROOT.glob("db/alembic/versions/*.py")]
    found = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    assert found == RELEASED


def test_history_is_linear_with_one_head():
    scripts = ScriptDirectory.from_config(Config(ROOT / "alembic.ini"))
    revisions = [r.revision for r in scripts.walk_revisions()]
    assert revisions == [
        "0020", "0019", "0018", "0017", "0016", "0015", "0014", "0013",
        "0012", "0011", "0010", "0009", "0008", "0007", "0006", "0005", "0004", "0003", "0002", "0001",
    ]
    assert len(scripts.get_heads()) == 1
