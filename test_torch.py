import torch
print("Torch version:", torch.__version__)
print("Torch CPU available:", torch.cuda.is_available() is False)
