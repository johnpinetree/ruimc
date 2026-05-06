FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies if needed (none apparent)

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the entire project
COPY . .

# Create logs directory
RUN mkdir -p logs

# Run the application
CMD ["python", "main.py"]