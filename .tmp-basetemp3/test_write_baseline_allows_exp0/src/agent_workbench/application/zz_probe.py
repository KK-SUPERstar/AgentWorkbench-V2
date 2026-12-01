def probe(conn):
    conn.execute('INSERT INTO probe (x) VALUES (1)')
