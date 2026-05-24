import os
import faiss
import numpy as np
from src.helper import load_pdf_file, text_split
from sklearn.feature_extraction.text import TfidfVectorizer
import pickle

# Load and process data
print("Loading and splitting PDF data...")
extracted_data_gen = load_pdf_file(data='data/')
all_metadata = list(text_split(extracted_data_gen))

print(f"Total chunks: {len(all_metadata)}")

# Generate "Embeddings" using TF-IDF (Torch-free)
print("Generating TF-IDF vectors...")
texts = [chunk.page_content for chunk in all_metadata]
vectorizer = TfidfVectorizer(max_features=1024, stop_words='english')
vectors = vectorizer.fit_transform(texts).toarray().astype('float32')

# Create FAISS index
print("Creating FAISS index...")
dimension = vectors.shape[1]
index = faiss.IndexFlatL2(dimension)
index.add(vectors)

# Save index and metadata
print("Saving locally to 'faiss_index/'...")
os.makedirs("faiss_index", exist_ok=True)
faiss.write_index(index, "faiss_index/index.faiss")

with open("faiss_index/vectorizer.pkl", "wb") as f:
    pickle.dump(vectorizer, f)

with open("faiss_index/metadata.pkl", "wb") as f:
    pickle.dump(all_metadata, f)

print("Done!")