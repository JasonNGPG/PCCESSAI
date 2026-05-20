import asyncio
from api.nl_router import run_cypher

async def check():
    r = await run_cypher("""
MATCH (n)
WHERE n:DailyPlan OR n:ShipmentPlan OR n:InventorySnapshot OR n:Batch OR n:ExceptionCase
RETURN labels(n)[0] AS label, count(n) AS cnt
ORDER BY label
""")
    for row in r:
        print(f"  {row['label']}: {row['cnt']}")

    # 爆仓预警验证
    r2 = await run_cypher(
        "MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch {sourceType:'FG'}) "
        "RETURN sum(coalesce(inv.msu, 0)) AS fgMSU"
    )
    r3 = await run_cypher(
        "MATCH (s:ShipmentPlan) RETURN sum(coalesce(s.plannedMSU, 0)) AS shipMSU"
    )
    r4 = await run_cypher(
        "MATCH (p:DailyPlan) WHERE p.line = '宝洁线' AND p.productType = '成品' "
        "AND p.isChangeOver = false RETURN count(p) AS planCount, sum(p.planMSU) AS totalPlanMSU"
    )
    fg_msu  = round(float(r2[0]["fgMSU"] or 0), 3) if r2 else 0
    sh_msu  = round(float(r3[0]["shipMSU"] or 0), 3) if r3 else 0
    pc      = r4[0]["planCount"] if r4 else 0
    pm      = round(float(r4[0]["totalPlanMSU"] or 0), 3) if r4 else 0
    print(f"\n  FG库存 MSU (source=FG): {fg_msu}")
    print(f"  计划发货 MSU:           {sh_msu}")
    print(f"  宝洁线成品排产行数:       {pc}")
    print(f"  宝洁线成品排产总MSU:      {pm}")
    print(f"  净库存(发货后):          {round(fg_msu - sh_msu, 3)}")
    print(f"  最终预测库存(+排产):      {round(fg_msu - sh_msu + pm, 3)}")

asyncio.run(check())
