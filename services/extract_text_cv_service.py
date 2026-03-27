from parsers.file_detector import detect_file_type
from parsers.pdf_parser import extract_text_from_pdf
from parsers.text_normalizer import normalize_text


class ExtractTextFromCVService:

    @staticmethod
    def extract(file_path: str) -> str:
        """
        Extract and normalize text from CV file
        """

        file_type = detect_file_type(file_path)

        if file_type == "pdf":
            raw_text = extract_text_from_pdf(file_path)

        else:
            raise ValueError(f"Unsupported file type: {file_type}")

        normalized_text = normalize_text(raw_text)

        return normalized_text