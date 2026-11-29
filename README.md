# mgfield - Magnetic field measurement
This software has been developed with OCISLY-ds to measure magnetic fields with a Raspberry Pi.
For more details, please contact OCISLY-ds.

[![OS-Type](https://img.shields.io/badge/OS%20Type-Linux-blue)]()
[![Python-Version](https://img.shields.io/badge/Python-3.9.2-blue)]()

### Installation
**This software is designed to be run on a Raspberry Pi!**
First navigate to ```/opt/```:
```
cd /opt
```
Then install all required APT-packages:
```
sudo apt install mariadb-server git 
```
If required, also install ```phpmyadmin``` and ```libapache2-mod-php``` to make PHP work with Apache. **Do not expose phpMyAdmin to the internet** - restrict it to the local network/VPN and use a dedicated database user that only has the privileges it needs. After that clone the repository:
```
git clone https://github.com/Zyzonix/mgfield.git
cd mgfield/
```
Now all required software is downloaded.

To install the service type:
```
sudo cp services/mgfield.service /etc/systemd/system/
```

Enable the service with:
```
sudo systemctl enable mgfield.service
```

Install required python packages:
```
sudo apt install python3-psutil i2c-tools libgpiod-dev python3-libgpiod ./packages/* 
```
The MySQL connector is installed by the ```.deb``` package above (```python3-mysql.connector```). On current Debian/Raspberry Pi OS (Bookworm and newer) ```pip3 install``` into the system Python is blocked (PEP 668), so create a virtual environment that can also see the apt packages:
```
python3 -m venv --system-site-packages /opt/mgfield/venv
```
Install additional python packages for physical sensor into the venv:
```
/opt/mgfield/venv/bin/pip install --upgrade RPi.GPIO adafruit-blinka adafruit-circuitpython-ads1x15
```
Create config directory and move config file:
```
sudo mkdir -p /etc/mgfield/
sudo cp config.json /etc/mgfield/
sudo chmod 600 /etc/mgfield/config.json
```
The config is looked up in this order: the path in the environment variable ```MGFIELD_CONFIG```, ```/etc/mgfield/config.json```, ```/root/.config/mgfield/config.json```.
And finally create the logfile directory:
```
sudo mkdir -p /var/log/mgfield/
```


### Execution
Directly over the console (the programm will interrupt when the window will be closed)
```
python3 main.py
```
Or via the system service
```
sudo systemctl start mgfield.service
```
To view the current status use:
```
sudo systemctl status mgfield.service
```
To view the log/consoleout in realtime use:
```
sudo journalctl -u mgfield.service
```

### Settings
The software can be configured through the config-file named ```config.json```. 

- Thereby that collecting all values from each measurement (x, y, z and out) might be to heavy for a Raspberry Pi, there's a switch called ```storeAllRawData``` in the config that can be used to en-/disable the storing of this data.
- Also a specific path to the temperature sensor must be provided config. If the device can't be opened the temperature is stored as ```NULL``` (no value) instead of a fake measurement. Existing databases must be migrated once with ```migrations/2026-11-29_temperature_nullable.sql```. The right format of the sensor's path is for example: ```/sys/bus/w1/devices/28-01204b515089/w1_slave```


### Data retention and robustness
- **Retention:** Raw measurements (`mgfield`) older than `retention.rawDataDays` (default **90**) are condensed to one row per minute (average, min, max of x/y/z/out) in `mgfield_minute` and then deleted. `mgfield_minute` is kept forever, so long-term data is never lost. `sysstats`, `netstats` and `temperature` older than `retention.statsDays` (default 365) are deleted. Set a value to `0` to keep that data forever. The job runs every `runIntervalHours` and processes one hour per transaction. In Grafana, query `mgfield` for recent and `mgfield_minute` for older ranges.
- **Database outages:** If MariaDB is not reachable, measurements are buffered in `buffer.spoolPath` (up to `buffer.maxSpoolMB`) and written in order once the connection is back. Lost connections are re-established automatically.
- **Shutdown:** `systemctl stop` (SIGTERM) finishes the running data set and stores it before exiting.
- **Existing databases:** run `migrations/2026-11-29_retention.sql` once (adds the `mgfield_minute` table and indexes on `time_utc`).

### SQL Value Meanings
**Each table contains two rows:**
Value Name | Meaning/Use type
---|---
```time_utc```|Timestamp of value in **UTC**
```time_local```|Timestamp of value in the system time zone of the Pi (e.g. ```Europe/Berlin```, ```+01:00``` in winter / ```+02:00``` in summer). Use ```time_utc``` for comparisons between stations.

**All other values are table-specific:**
Table | Value Name | Meaning/Use type
---|---|---
```mgfield```|```x_value```|X-Value per measurement
```mgfield```|```y_value```|Y-Value per measurement
```mgfield```|```z_value```|Z-Value per measurement
```mgfield```|```out_value```|OUT-Value per measurement
```mgfield```|```measurement_duration```|Time delta of the single measurement
```netstats```|```hostname```|Local hostname from ```/etc/hosts```
```netstats```|```local_ip```|Local IP
```netstats```|```packets_sent```|Packets sent
```netstats```|```packets_recv```|Packets received
```netstats```|```errin```|Incoming packets with errors
```netstats```|```errout```|Outgoing packets with errors
```netstats```|```dropin```|Dropped incoming packets
```netstats```|```dropout```|Dropped outgoing packets
```netstats```|```target1```|Any target configured to be pinged
```netstats```|```target2```|Any target configured to be pinged
```netstats```|```target3```|Any target configured to be pinged
```sysstats```|```cpu_speed```|CPU Speed in MHz
```sysstats```|```cpu_usage```|Current CPU usage in %
```sysstats```|```cpu_ctx_switches```| CPU CTX Switches
```sysstats```|```cpu_interrupts```| CPU interrupts since last boot
```sysstats```|```cpu_soft_interrupts```| CPU soft interrupts since last boot
```sysstats```|```ram_total```|Total RAM in MB
```sysstats```|```ram_free```|Free RAM in MB
```sysstats```|```ram_used```|Used RAM in MB
```sysstats```|```ram_cached```|Cached RAM in MB
```sysstats```|```ram_free_wcache_perc```|Free RAM in % with cache
```sysstats```|```ram_free_wocache_perc```|Free RAM in % without cache
```sysstats```|```cpu_thermal```|Raspberry Pi's CPU Temperature
```sysstats```|```uptime```|Uptime since last reboot in seconds
```temperature```|```temperature_value```|Current temperature in °C

-----
This software was earlier named ```MGFieldPy```.
