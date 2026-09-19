import sqlite3

con = sqlite3.connect("relay.db")

rows = con.execute(
    """
    SELECT ticket_id, knowledge_id
    FROM ticket_knowledge
    ORDER BY ticket_id, knowledge_id
    """
).fetchall()

print(rows)

con.close()