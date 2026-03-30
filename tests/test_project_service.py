import unittest

from services.project_service import extract_projects


class TestProjectService(unittest.TestCase):

    def test_extract_projects_from_personal_projects_section(self):
        raw_lines = [
            "raihan khoerul imam",
            "linkedin.com/in/raihanki | 089662076324 | raihanki02@gmail.com | raihanki.github.io | github.com/raihanki",
            "skills ____________________________________________________________________________________________",
            "- golang | php | java | javascript | sql",
            "- laravel | react | jquery | spring boot | docker",
            "- mysql | postgresql | oracle | mongodb",
            "experiences ______________________________________________________________________________________",
            "backend developer, contract pt inovasi niaga integrasi / waizly october 2024 – now",
            "- developed an omni-channel system integrated with multiple e-commerce platforms such as tokopedia, lazada, tiktok shop, shopee,",
            "shopify, and offline stores using laravel framework..",
            "- designed and create apis for warehouse operations such as stock adjustments, inbound, and outbound.",
            "- created and managed asynchronous jobs to efficiently handle backend processes using laravel queue..",
            "- implemented rabbitmq for services communication",
            "- applied best practices in backend development to ensure optimal performance and minimal downtime..",
            "education _______________________________________________________________________________________",
            "d3 application software engineering telkom university 2020 - 2023",
            "personal projects _________________________________________________________________________________",
            "- fuuboro : social media application to make friends in events",
            "backend developer  go / golang, postgresql, rabbitmq, websocket .",
            "- creating api endpoints using go standard library  net/http .",
            "- designing postgresql database and relational schema.",
            "- built areal-time 1-on-1 chat system using gorilla websocket.",
            "- letsgopolls : api for managing polls with real-time updates",
            "backend developer  go / golang, postgresql .",
            "- creating api endpoints using go standard library  net/http  and postgresql for database.",
            "- implementing real time using websocket.",
        ]

        projects = extract_projects(raw_lines)

        self.assertGreaterEqual(len(projects), 2)

        names = [item.get("nama_project", "").lower() for item in projects]
        self.assertTrue(any("fuuboro" in name for name in names))
        self.assertTrue(any("letsgopolls" in name for name in names))

        all_tools = []
        all_roles = []
        for project in projects:
            all_tools.extend(project.get("tools_yang_digunakan") or [])
            all_roles.extend(project.get("peran_dalam_projek") or [])

        tools_text = " ".join(str(item).lower() for item in all_tools)
        roles_text = " ".join(str(item).lower() for item in all_roles)

        self.assertIn("go", tools_text)
        self.assertIn("postgresql", tools_text)
        self.assertIn("backend developer", roles_text)


if __name__ == "__main__":
    unittest.main()
