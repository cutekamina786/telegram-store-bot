"""Quick test to verify database connection and seeded data."""
import asyncio
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from database import init_db, seed_data, get_db


async def test():
    await init_db()
    print("OK - MongoDB connected & indexes created!")

    await seed_data()
    print("OK - Data seeded!")

    db = await get_db()

    cats = await db.categories.find({}, {"_id": 0}).sort("id", 1).to_list(length=None)
    print(f"\nCategories ({len(cats)}):")
    for c in cats:
        print(f"  {c['name']}")

    prods = await db.products.find({}, {"_id": 0}).sort("id", 1).to_list(length=None)
    print(f"\nProducts ({len(prods)}):")
    for p in prods:
        print(f"  #{p['id']} {p['name']} - Rs{p['price']}")

    print("\nOK - Everything works! Database is connected and ready.")


asyncio.run(test())
