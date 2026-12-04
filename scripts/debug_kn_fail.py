import backend.shared.persistence.dialects.kingbase.dialect  # noqa
from sqlalchemy import create_engine, text

eng = create_engine("kingbase+psycopg2://ywops:local-test-kingbase@192.168.27.129:54321/yw_agent")
with eng.connect() as c:
    rows = c.execute(text(
        "SELECT document_id, version, status, process_step "
        "FROM public.document_version ORDER BY created_at DESC LIMIT 5"
    )).fetchall()
    for r in rows:
        print(r)
