try:
    import faiss
    import numpy as np
    d = 64
    nb = 1000
    xb = np.random.random((nb, d)).astype('float32')
    index = faiss.IndexFlatL2(d)
    index.add(xb)
    print("FAISS works! Index size:", index.ntotal)
except Exception as e:
    print("FAISS failed:", e)
