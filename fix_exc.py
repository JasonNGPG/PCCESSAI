import asyncio
from datetime import date
from api.excel_importer import generate_exception_cases
from api.nl_router import run_cypher, invalidate_snapshot_cache

async def fix():
    r = await run_cypher("""
MATCH (r:Rule)
WITH r.ruleCode AS code, collect(r) AS nodes
WHERE size(nodes) > 1
UNWIND nodes[1..] AS dup
DETACH DELETE dup
RETURN count(dup) AS deleted
""")
    print("Deleted duplicate Rules:", r)
    r2 = await run_cypher("MATCH (exc:ExceptionCase {source:'auto'}) DETACH DELETE exc RETURN count(exc) AS n")
    print("Deleted old ExceptionCases:", r2)
    invalidate_snapshot_cache()
    n = await generate_exception_cases(date(2026, 5, 14))
    print("New ExceptionCases generated:", n)

asyncio.run(fix())
