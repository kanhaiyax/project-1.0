from pypdf import PdfReader
import os
from typing import List

class Document:
    def __init__(self, page_content, metadata=None):
        self.page_content = page_content
        self.metadata = metadata or {}

#Extract Data From the PDF File (Memory efficient)
def load_pdf_file(data):
    for file in os.listdir(data):
        if file.endswith(".pdf"):
            path = os.path.join(data, file)
            reader = PdfReader(path)
            for page_num, page in enumerate(reader.pages):
                text = page.extract_text()
                if text:
                    yield Document(page_content=text, metadata={"source": path, "page": page_num})

#Split the Data into Text Chunks (Memory efficient generator)
def text_split(extracted_data_generator):
    chunk_size = 500
    chunk_overlap = 20
    
    for doc in extracted_data_generator:
        text = doc.page_content
        start = 0
        while start < len(text):
            end = start + chunk_size
            chunk = text[start:end]
            yield Document(page_content=chunk, metadata=doc.metadata)
            start += chunk_size - chunk_overlap
            if start >= len(text):
                break