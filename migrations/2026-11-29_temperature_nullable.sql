-- A temperature sensor that cannot be read is now stored as NULL instead of 0.00.
-- Run once on existing databases:
ALTER TABLE `temperature` MODIFY `temperature_value` float NULL;
