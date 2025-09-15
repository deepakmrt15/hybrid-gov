
FROM python:3.11-slim

# Set working directory inside container
WORKDIR /app

# Copy requirements file and install dependencies
COPY requirements.txt .
RUN python3 -m pip install --no-cache-dir -r requirements.txt

# Copy the entire project folder contents into /app in the container
COPY . .

# Default command to run your glossary_app.py inside glossarysyncagent folder
ENV PYTHONPATH=/app
CMD ["python3", "glossarysync/glossary-app.py"]

