import os
from aiohttp import web
from pathlib import Path

current_dir = Path(__file__).parent if "__file__" in locals() else Path.cwd()
routes = web.RouteTableDef()

@routes.get("/", allow_head=True)
async def root_route_handler(request):
    template_path = os.path.join(current_dir, 'templates', 'home.html')
    
    if os.path.exists(template_path):
        return web.FileResponse(template_path)
    else:
        return web.Response(text='<h1 align="center"><a href="https://t.me/Movies_Arc"><b>Movies Arc</b></a></h1>', content_type='text/html')
