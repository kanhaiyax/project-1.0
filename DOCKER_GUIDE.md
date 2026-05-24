# 🐳 Dockerization & Container Management Guide
## Flask-based Medical Chatbot Platform

This guide provides a comprehensive, step-by-step walkthrough to build, run, push, and pull the **Medical Chatbot** using Docker containers. 

Containerization guarantees that the application runs identically across all environments (Local, AWS, Azure, Render, or staging servers) by bundling the python runtime, libraries, vector index configurations, and code dependencies into a single isolated unit.

---

## 📋 Table of Contents
1. [Prerequisites & Docker Installation](#1-prerequisites--docker-installation)
2. [Understanding the Docker Configuration](#2-understanding-the-docker-configuration)
3. [Building & Running the Container Locally](#3-building--running-the-container-locally)
4. [Container Push & Pull Operations (Docker Hub)](#4-container-push--pull-operations-docker-hub)
5. [AWS ECR (Elastic Container Registry) Push & Pull](#5-aws-ecr-elastic-container-registry-push--pull)
6. [Best Practices for Production Deployment](#6-best-practices-for-production-deployment)

---

## 1. Prerequisites & Docker Installation

### 🖥️ Windows (Recommended Setup)
Since your system is running **Windows**, the modern and performant way to run Docker is via **Docker Desktop** backed by the **WSL 2 (Windows Subsystem for Linux)** engine.

1. **Enable Hardware Virtualization**:
   - Enter your BIOS/UEFI settings on system startup (usually pressing `F2`, `F10`, or `Del`).
   - Enable **Intel Virtualization Technology (VT-x)** or **AMD-V** (SVM).
2. **Install or Update WSL 2**:
   - Open PowerShell as Administrator and execute:
     ```powershell
     wsl --install
     wsl --update
     ```
3. **Download and Install Docker Desktop**:
   - Download the official installer from [Docker Desktop for Windows](https://www.docker.com/products/docker-desktop/).
   - Run the installer and ensure **"Use WSL 2 instead of Hyper-V (recommended)"** is checked.
   - Restart your computer when prompted.
4. **Verify Installation**:
   - Open PowerShell or command prompt and run:
     ```powershell
     docker --version
     docker compose version
     ```

### 🍎 macOS
1. Download the installer from the Docker website:
   - Select **Apple Silicon (M1/M2/M3)** or **Intel Chip** depending on your Mac hardware.
2. Drag the Docker icon to your `Applications` folder and open it to complete configuration.

### 🐧 Linux (Ubuntu/Debian example)
Run the following commands in the terminal to set up Docker Engine:
```bash
sudo apt-get update
sudo apt-get install ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg

echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENODE") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt-get update
sudo apt-get install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

---

## 2. Understanding the Docker Configuration

Your workspace is configured with an optimized setup to ensure clean, lightweight, and secure containerization.

### A. The `Dockerfile`
This file defines the steps to package the Flask environment:
```dockerfile
FROM python:3.10-slim-buster

# Define working directory
WORKDIR /app

# Copy application files into the container
COPY . /app

# Install dependencies (RAG libraries, deep-translator, Flask, etc.)
RUN pip install -r requirements.txt

# Bind to 0.0.0.0 and port 8080 for network access
CMD ["python3", "app.py"]
```

### B. The `.dockerignore` (Created for You)
To prevent container bloating and security leaks, we created a `.dockerignore` file. This prevents copying sensitive credentials, large temporary caches, and local database stores into the static image structure:
```text
.git
.github
__pycache__/
*.pyc
.env
chatbot.db
instance/
.venv
venv/
medical_chatbot.egg-info/
```
> [!IMPORTANT]  
> Never bake `.env` files into a built Docker image. Baking credentials makes the image insecure and impossible to distribute safely. Instead, inject variables dynamically at container launch!

---

## 3. Building & Running the Container Locally

Open PowerShell or Command Prompt in the directory `c:\Users\Acer\Downloads\Build-a-Complete-Medical-Chatbot-with-LLMs-LangChain-Pinecone-Flask-AWS` and run these commands:

### Step 1: Build the Docker Image
Compile the local files and install dependencies:
```bash
docker build -t medical-chatbot:latest .
```
- `-t medical-chatbot:latest`: Tags your image with a human-readable repository name (`medical-chatbot`) and version tag (`latest`).
- `.`: Indicates the build context is the current directory.

### Step 2: Run the Container
Launch the container as a detached background service, map the network ports, and pass your local `.env` variables safely:
```bash
docker run -d -p 8080:8080 --env-file .env --name medical-chatbot-app medical-chatbot:latest
```
- `-d`: Runs the container in the background (detached mode).
- `-p 8080:8080`: Maps port `8080` of your host computer to port `8080` inside the container.
- `--env-file .env`: Safely loads your API keys (`OPENAI_API_KEY`, Pinecone configs, etc.) into the container runtime.
- `--name medical-chatbot-app`: Names the active container instance.

### Step 3: Verify & Monitor
Check if the container is running and listen to its console printouts:
```bash
# List active containers
docker ps

# Check the server logs (RAG startup, database initialization, etc.)
docker logs medical-chatbot-app

# Monitor logs in real-time
docker logs -f medical-chatbot-app
```

Now, open your browser and navigate to **`http://localhost:8080`** to test your running container!

### Step 4: Stopping the Container
```bash
# Stop the running container instance
docker stop medical-chatbot-app

# Remove the container instance to free up resource names
docker rm medical-chatbot-app
```

---

## 4. Container Push & Pull Operations (Docker Hub)

Docker Hub is the primary public/private cloud repository for hosting Docker images.

### Step 1: Create a Docker Hub Repository
1. Sign up/Log in at [Docker Hub](https://hub.docker.com/).
2. Click **Create Repository**.
3. Set the Repository Name to `medical-chatbot` and set visibility to **Private** (recommended since this is a custom application) or **Public**.

### Step 2: Authenticate from your Shell
Run the login command in your terminal and enter your Docker Hub username and password/access token:
```bash
docker login
```

### Step 3: Tag the Image for Your Hub Registry
Docker requires the image to be tagged with your exact Docker Hub username before pushing:
```bash
docker tag medical-chatbot:latest <your_username>/medical-chatbot:latest
```
*Example:* `docker tag medical-chatbot:latest johndoe/medical-chatbot:latest`

### Step 4: Push to Docker Hub
Upload the image layers to the cloud registry:
```bash
docker push <your_username>/medical-chatbot:latest
```
Docker will efficiently push each layer. Once done, your team, staging servers, or cloud providers can pull this identical image.

### Step 5: Pull and Deploy Anywhere
To pull and run your image on any server in the world, simply log in and run:
```bash
# Download the container image from the cloud
docker pull <your_username>/medical-chatbot:latest

# Run the pulled container instantly
docker run -d -p 8080:8080 --env-file .env --name medical-chatbot-running <your_username>/medical-chatbot:latest
```

---

## 5. AWS ECR (Elastic Container Registry) Push & Pull

For cloud deployments on AWS (EC2, ECS, or EKS), AWS ECR is the industry standard.

### Step 1: Login to AWS ECR
Authenticate your local Docker client with your AWS Registry credentials (requires [AWS CLI](https://aws.amazon.com/cli/) installed and configured):
```bash
aws ecr get-login-password --region <your-region> | docker login --username AWS --password-stdin <your-aws-account-id>.dkr.ecr.<your-region>.amazonaws.com
```

### Step 2: Create a Private Repository in AWS
```bash
aws ecr create-repository --repository-name medical-chatbot --region <your-region>
```

### Step 3: Tag for ECR
```bash
docker tag medical-chatbot:latest <your-aws-account-id>.dkr.ecr.<your-region>.amazonaws.com/medical-chatbot:latest
```

### Step 4: Push to AWS ECR
```bash
docker push <your-aws-account-id>.dkr.ecr.<your-region>.amazonaws.com/medical-chatbot:latest
```

### Step 5: Pull from AWS ECR
```bash
docker pull <your-aws-account-id>.dkr.ecr.<your-region>.amazonaws.com/medical-chatbot:latest
```

---

## 6. Best Practices for Production Deployment

> [!TIP]  
> **1. Data Persistence (Database Volume Mapping)**
> By default, any signups, messages, or appointments stored in the SQLite database (`chatbot.db`) inside the container will be deleted when the container is stopped.
> To persist this data across container recreation, mount a directory from your host machine into the container using a Docker Volume:
> ```bash
> docker run -d -p 8080:8080 --env-file .env -v c:/Users/Acer/chatbot_data:/app/instance --name medical-chatbot-app medical-chatbot:latest
> ```
> This maps `/app/instance` (where SQLite stores `chatbot.db`) to the host path `c:/Users/Acer/chatbot_data`.

> [!TIP]  
> **2. Environment Variables Injection**
> In platforms like AWS ECS, Azure App Service, or Render, you don't use `--env-file .env`. Instead, navigate to the cloud console, find the **Environment Variables / Configuration** tab, and enter the variables there. The platform will automatically inject them securely at runtime.
