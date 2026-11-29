#!/usr/bin/env python3
#
# written by ZyzonixDev
# published by ZyzonixDevelopments
#
# Copyright (c) 2024 ZyzonixDevelopments
#
# date created  | 29-03-2024 16:56:44
# 
# file          | scripts/physicalSensor.py
# project       | mgfield
# file version  | 1.0
#
from scripts.logHandler import logging

class physicalSensor():
    import threading
    import board
    import busio
    import adafruit_ads1x15.ads1115 as ADS
    from adafruit_ads1x15.analog_in import AnalogIn

    # I2C bus and ADC channels are created once and shared by all measurement threads
    _channels = None
    _lock = threading.Lock()

    # initializes the I2C interface and ADC channels on first use
    def _getChannels():
        with physicalSensor._lock:
            if physicalSensor._channels is None:
                i2c = physicalSensor.busio.I2C(physicalSensor.board.SCL, physicalSensor.board.SDA)
                # creating the ADC object using the I2C bus located at 0x48 for fluxgate sensor 1
                ads1 = physicalSensor.ADS.ADS1115(i2c, address=0x48)
                # creating input for x,y,z axis located at P0, P1, P2 and out at P3
                physicalSensor._channels = tuple(
                    physicalSensor.AnalogIn(ads1, pin)
                    for pin in (physicalSensor.ADS.P0, physicalSensor.ADS.P1, physicalSensor.ADS.P2, physicalSensor.ADS.P3)
                )
            return physicalSensor._channels

    # Funktion für den Input vom Sensor
    def sensor():
        channels = physicalSensor._getChannels()
        # reads are serialized, the I2C bus must not be accessed concurrently
        with physicalSensor._lock:
            x, y, z, out = (float(channel.value) for channel in channels)
        logging.writeDebugHigh("[MGField] got the following values: x=" + str(x) + ", y=" + str(y) + ", z=" + str(z) + ", out=" + str(out))

        return x, y, z, out

    def temperatureSensor(self):
        # open data
        try:
            # unique ID for DS18B20 sensor
            sensor = open(self.temperatureSensorPath)
            temp_raw = sensor.read()
            sensor.close()

            # calculate temperature
            temp_string = temp_raw.split("\n")[1].split(" ")[9]
            temp = float(temp_string[2:]) / 1000
            value = round(temp, 2)
            logging.writeDebug("[Temperature] got " + str(value) + " from sensor")

        # if temperature sensor cannot be accessed, return None (stored as NULL),
        # 0.00 would be indistinguishable from a real measurement
        except Exception:
            value = None
            logging.writeDebug("Failed to access temperature sensor")
        return value
