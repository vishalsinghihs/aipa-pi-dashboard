PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS sensors (
 id INTEGER PRIMARY KEY,
 name TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK(length(trim(name)) BETWEEN 1 AND 80),
 unit TEXT NOT NULL CHECK(length(trim(unit)) BETWEEN 1 AND 30),
 min_value REAL,
 max_value REAL,
 CHECK((min_value IS NULL AND max_value IS NULL) OR
       (min_value IS NOT NULL AND max_value IS NOT NULL AND
        typeof(min_value) IN ('real','integer') AND typeof(max_value) IN ('real','integer') AND
        min_value >= -1.0e308 AND max_value <= 1.0e308 AND min_value <= max_value))
);
CREATE TABLE IF NOT EXISTS readings (
 id INTEGER PRIMARY KEY,
 sensor_id INTEGER NOT NULL REFERENCES sensors(id) ON DELETE RESTRICT,
 observed_at TEXT NOT NULL CHECK(length(observed_at) = 26 AND
   datetime(substr(observed_at,1,19),'+0 seconds') IS NOT NULL AND
   datetime(substr(observed_at,1,19),'+0 seconds')=substr(observed_at,1,19) AND
   substr(observed_at,20,1)='.' AND substr(observed_at,21) NOT GLOB '*[^0-9]*'),
 value REAL NOT NULL CHECK(typeof(value) IN ('real','integer') AND value BETWEEN -1.0e308 AND 1.0e308),
 UNIQUE(sensor_id, observed_at)
);
CREATE TRIGGER IF NOT EXISTS readings_range_insert BEFORE INSERT ON readings
WHEN EXISTS (SELECT 1 FROM sensors WHERE id=NEW.sensor_id AND min_value IS NOT NULL
             AND (NEW.value < min_value OR NEW.value > max_value))
BEGIN SELECT RAISE(ABORT,'Reading outside configured sensor range'); END;
CREATE TRIGGER IF NOT EXISTS readings_range_update BEFORE UPDATE OF value,sensor_id ON readings
WHEN EXISTS (SELECT 1 FROM sensors WHERE id=NEW.sensor_id AND min_value IS NOT NULL
             AND (NEW.value < min_value OR NEW.value > max_value))
BEGIN SELECT RAISE(ABORT,'Reading outside configured sensor range'); END;
