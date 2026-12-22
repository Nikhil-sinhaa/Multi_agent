FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --timeout 90 --no-cache-dir -r requirements.txt && useradd --create-home planner
COPY main.py frontend.py trip.py limits.py storage.py ./
COPY itinerary.py guide.py destinations.py ./
COPY assets/ assets/
COPY .streamlit/config.toml .streamlit/
COPY tools/ tools/
USER planner
EXPOSE 8501
CMD ["streamlit", "run", "frontend.py", "--server.address=0.0.0.0", "--server.headless=true", "--browser.gatherUsageStats=false"]
