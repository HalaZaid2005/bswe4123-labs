# Lab 7 - one image for all our Python services; compose.yaml chooses what each container runs.
FROM python:3.12-slim
WORKDIR /app

# Copy the code and install the libraries
COPY . .
RUN pip install --no-cache-dir -r requirements.txt

# Default command; compose.yaml replaces it for each service
CMD ["python", "-c", "print('choose a command in compose.yaml')"]