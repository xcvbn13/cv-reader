from services.education_service import extract_education_level
from services.experience_service import extract_experience_context
from services.extract_text_cv_service import ExtractTextFromCVService
from services.certification_service import extract_certifications
from services.contact_links_service import extract_contact_links
from services.summary_profile_service import extract_summary_profile
from services.skills_service import extract_skills
from services.project_service import extract_projects
from utils.split_line import split_lines

class MatchingService:

    @staticmethod
    def match(cv_path: str, jd_text: str):

        cv_text = ExtractTextFromCVService.extract(cv_path)

        cv_text_lined = split_lines(cv_text)

        contact_links = extract_contact_links(cv_text)

        summary_profile = extract_summary_profile(cv_text_lined)

        cv_edu = extract_education_level(cv_text_lined)
        experience = extract_experience_context(
            lines=cv_text_lined,
            strong_same_line_raw_score_threshold=88.0,
        )

        certifications = extract_certifications(cv_text_lined)

        skills = extract_skills(cv_text_lined)
        projects = extract_projects(cv_text_lined)

        return {
            "linkedin_url": contact_links["linkedin_url"],
            "portfolio_url": contact_links["portfolio_url"],
            "summary_profile": summary_profile,
            "education": cv_edu,
            "experience": experience,
            "certifications": certifications,
            "skills": skills,
            "projects": projects,
            # "raw_text": cv_text_lined,
        }
    
    # @staticmethod
    # def ranking_candidates(all_cv_path: list, jd_text: str, top_k=5):
    #     scores = []
    #     for cv_path in all_cv_path:
    #         match_result = MatchingService.match(cv_path, jd_text)
    #         # score = match_result["score"]
    #         scores.append({
    #             "cv_path": cv_path,
    #             # "score": score,
    #             "match_result": match_result
    #         })

    #     # Sort candidates by score in descending order
    #     sorted_candidates = sorted(scores, key=lambda x: x.get("score", 0), reverse=True)

    #     # Return top K candidates
    #     return sorted_candidates[:top_k]
