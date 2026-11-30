import time, pathlib, sys
sys.path.append(str(pathlib.Path(__file__).parent))
from src.circuit_rag.pipeline import index_document
from src.circuit_rag.config import get_settings

def main():
    settings = get_settings()
    pending = pathlib.Path('data/pending_uploads')
    for pdf in pending.glob('*.pdf'):
        print(f'Indexing {pdf.name}...')
        start = time.time()
        success, count = index_document(pdf, settings)
        elapsed = time.time() - start
        print(f'Done {pdf.name}: success={success}, chunks={count}, time={elapsed:.2f}s')

if __name__ == '__main__':
    main()
