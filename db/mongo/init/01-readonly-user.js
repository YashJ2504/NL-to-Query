// Runs once, on first start of an empty volume (as the root user, in MONGO_INITDB_DATABASE).
// Creates the read-only user the query path uses.
const dbName = process.env.MONGO_INITDB_DATABASE || "store";
const target = db.getSiblingDB(dbName);

target.createUser({
  user: process.env.MONGO_RO_USER || "store_reader",
  pwd: process.env.MONGO_RO_PASSWORD || "reader_pw",
  roles: [{ role: "read", db: dbName }],
});
