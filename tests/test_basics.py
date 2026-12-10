from app.ai import JOKES, SYSTEM
from app.models import Base

def test_jokes():
    assert len(JOKES)>=5

def test_identity():
    assert 'yordamchisisan' in SYSTEM

def test_tables():
    assert {'users','conversations','messages','business_connections','admin_settings','important_messages','broadcasts','broadcast_recipients','notification_logs','audit_logs'} <= set(Base.metadata.tables)
