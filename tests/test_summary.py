import math, io, unittest
from contextlib import redirect_stdout
import elevation_route as r

class Summary(unittest.TestCase):
    def check_route(self, heights, net, fitness, label):
        cs=[r.Coordinate(0,math.degrees(x/r.EARTH_RADIUS_METERS)) for x in (0,60,140)]
        ps=[r.ElevationPoint(c.latitude,c.longitude,h,'','') for c,h in zip(cs,heights)]
        stream=io.StringIO()
        with redirect_stdout(stream):
            r.display_results(cs,ps)
        summary=stream.getvalue().split("FINAL ROUTE SUMMARY")[-1]
        print(heights,summary.splitlines()[5:8])
        self.assertIn("Final grade               : "+net,summary)
        self.assertIn("Fitness grade             : "+fitness,summary)
        self.assertIn("Final fitness             : "+label,summary)
    def test_return(self): self.check_route([100,112,100],'+0.00%','17.14%','Very Difficult')
    def test_up(self): self.check_route([100,104,112],'+8.57%','8.57%','Moderate')
    def test_down(self): self.check_route([112,108,100],'-8.57%','8.57%','Moderate')
    def test_flat(self): self.check_route([100]*3,'+0.00%','0.00%','Easy')
    def test_partial(self): self.check_route([100,110,104],'+2.86%','11.43%','Difficult')
