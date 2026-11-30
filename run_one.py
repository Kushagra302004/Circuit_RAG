import time, pathlib, sys
sys.path.append(str(pathlib.Path(__file__).parent))
from src.circuit_rag.pipeline import index_document
from src.circuit_rag.config import get_settings
pdf_path = pathlib.Path('data/pending_uploads/CIRCULAR WAVEGUIDE- Lec 32 to 44.pdf')
settings = get_settings()
start = time.time()
success, count = index_document(pdf_path, settings)
elapsed = time.time() - start
print(f'Success={success}, chunks={count}, time={elapsed:.2f}s')
