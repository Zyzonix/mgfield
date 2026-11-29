-- Run once on existing databases (MariaDB >= 10.1).
-- Adding the indexes can take a while on large tables.

ALTER TABLE `mgfield`     ADD INDEX IF NOT EXISTS `idx_time_utc` (`time_utc`);
ALTER TABLE `sysstats`    ADD INDEX IF NOT EXISTS `idx_time_utc` (`time_utc`);
ALTER TABLE `netstats`    ADD INDEX IF NOT EXISTS `idx_time_utc` (`time_utc`);
ALTER TABLE `temperature` ADD INDEX IF NOT EXISTS `idx_time_utc` (`time_utc`);

-- Long-term storage for raw data older than retention.rawDataDays
CREATE TABLE IF NOT EXISTS `mgfield_minute` (
  `time_utc` datetime NOT NULL,
  `sample_count` int(11) NOT NULL,
  `x_avg` double NOT NULL,
  `x_min` float NOT NULL,
  `x_max` float NOT NULL,
  `y_avg` double NOT NULL,
  `y_min` float NOT NULL,
  `y_max` float NOT NULL,
  `z_avg` double NOT NULL,
  `z_min` float NOT NULL,
  `z_max` float NOT NULL,
  `out_avg` double NOT NULL,
  `out_min` float NOT NULL,
  `out_max` float NOT NULL,
  PRIMARY KEY (`time_utc`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
