-- Run as database administrator against the DEDICATED database selected in SESSION08_DB_NAME.
-- MySQL 8.0.16+ or modern MariaDB (InnoDB). Does not drop or overwrite data.
CREATE TABLE IF NOT EXISTS shift_totals (
 shift_id INT PRIMARY KEY,
 shift_name VARCHAR(80) NOT NULL,
 total_parts BIGINT NOT NULL DEFAULT 0,
 passed_parts BIGINT NOT NULL DEFAULT 0,
 rejected_parts BIGINT NOT NULL DEFAULT 0,
 CHECK(total_parts >= 0 AND passed_parts >= 0 AND rejected_parts >= 0
       AND total_parts = passed_parts + rejected_parts)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS inspection_results (
 id BIGINT PRIMARY KEY AUTO_INCREMENT,
 inspection_time DATETIME(6) NOT NULL,
 part_number VARCHAR(50) NOT NULL,
 result ENUM('PASS','REJECT') NOT NULL,
 reason VARCHAR(255) NULL,
 shift_id INT NOT NULL,
 source ENUM('MANUAL_TEST','CSV_UPLOAD','ADAPTER_UNVERIFIED') NOT NULL,
 source_ref VARCHAR(255) NOT NULL,
 event_id VARCHAR(128) NULL,
 UNIQUE KEY uq_event(source,event_id),
 FOREIGN KEY(shift_id) REFERENCES shift_totals(shift_id),
 CHECK((result='PASS' AND reason IS NULL) OR (result='REJECT' AND reason IS NOT NULL AND CHAR_LENGTH(TRIM(reason))>0)),
 INDEX idx_time(inspection_time),
 INDEX idx_result(result)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS session08_query_log (
 id BIGINT PRIMARY KEY AUTO_INCREMENT,
 logged_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 operation VARCHAR(40) NOT NULL,
 status VARCHAR(32) NOT NULL,
 query_text TEXT NOT NULL,
 details TEXT NOT NULL
) ENGINE=InnoDB;
INSERT INTO shift_totals(shift_id,shift_name) VALUES(1,'Shift A')
ON DUPLICATE KEY UPDATE shift_id=shift_id;
