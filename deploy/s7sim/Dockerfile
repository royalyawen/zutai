FROM python:3.11-slim

WORKDIR /app
RUN pip install --no-cache-dir python-snap7==2.0.2
COPY s7_simulator.py /app/s7_simulator.py

EXPOSE 102 15020
CMD ["python", "/app/s7_simulator.py", "--config", "/config/s7_simulator_config.json", "--s7-port", "102", "--http-port", "15020"]
