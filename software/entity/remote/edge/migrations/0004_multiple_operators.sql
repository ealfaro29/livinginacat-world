CREATE TABLE operator_new (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    salt TEXT NOT NULL,
    verifier TEXT NOT NULL
);
INSERT INTO operator_new (id, username, salt, verifier)
    SELECT id, username, salt, verifier FROM operator;
DROP TABLE operator;
ALTER TABLE operator_new RENAME TO operator;
