from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """25 per page by default; dropdowns can ask for more with ?page_size= (max 1000)."""
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 1000
