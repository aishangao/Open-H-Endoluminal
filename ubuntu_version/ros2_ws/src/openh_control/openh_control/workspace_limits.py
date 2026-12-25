"""V5 tilt-plane lookahead. Distances and public crank angles in degrees."""
import numpy as np


def scan(d, xy, direction, limit, bounds=None):
    # Intersect this line with the tilt disk, then look for the first violation.
    proj = xy @ direction
    half = np.sqrt(max(0., limit**2 - xy@xy + proj**2))
    ends = np.array([-half-proj, half-proj])
    n = max(1, int(np.ceil(max(abs(ends)) / .05)))
    # Resolve the last fraction of a step more finely near the current pose.
    near = np.minimum(abs(ends), .10)
    distances = np.column_stack((np.zeros(2),
        np.sign(ends)[:, None]*near[:, None]*np.linspace(.01, 1, 100),
        ends[:, None]*np.linspace(1/n, 1, n)))
    distances = np.sort(abs(distances), axis=1)*np.sign(ends)[:, None]
    angles, valid = batch(d, xy + distances.reshape(-1, 1)*direction)

    def reach(mask):
        steps = np.cumprod(mask.reshape(distances.shape), axis=1).sum(axis=1)
        return distances[np.arange(2), np.maximum(0, steps-1)]

    geometry = reach(valid)
    if bounds is None:
        return geometry, geometry.copy()
    low, high = np.asarray(bounds).T
    allowed = valid & ((angles >= low) & (angles <= high)).all(axis=1)
    return geometry, reach(allowed)


def batch(d, points):
    """Vectorize cone pose, IK, crank leverage and ball swing for both sides."""
    x, y = points.T
    tilt = np.radians(np.hypot(x, y))
    az = np.arctan2(y, x)
    a = np.arctan2(np.sin(tilt)*np.sin(az), np.cos(tilt))
    b = np.arcsin(np.sin(tilt)*np.cos(az))
    ca, sa, cb, sb = np.cos(a), np.sin(a), np.cos(b), np.sin(b)
    rot = np.array([[cb, np.zeros_like(a), sb], [-sa*sb, ca, sa*cb],
                    [-ca*sb, -sa, ca*cb]]).transpose(2, 0, 1)
    ball = d.pivot + d.sleeve_ball @ rot.transpose(0, 2, 1)
    offset = np.einsum("nki,kij->nkj", ball-d.servo_axes, d.axis_frames)
    offset[:, :, 2] -= d.ball_lift
    u, v, _ = offset.transpose(2, 0, 1)
    planar = np.hypot(u, v)
    cosine = ((offset**2).sum(axis=2) + d.radii**2 - d.lengths**2) / (
        2*d.radii*np.maximum(planar, 1e-8))
    separation = np.arccos(np.clip(cosine, -1, 1))
    phase = np.arctan2(v, u)
    delta = (phase[..., None] + separation[..., None]*[1,-1]
             - d.neutral[:, None] + np.pi) % (2*np.pi) - np.pi
    q = d.neutral + np.take_along_axis(delta, abs(delta).argmin(2)[..., None], 2)[..., 0]
    leverage = planar*d.radii*np.sin(separation)/d.lengths
    valid = (planar >= 1e-8) & (abs(cosine) <= 1) & (leverage > 1)
    offset[:, :, 0] -= d.radii*np.cos(q)
    offset[:, :, 1] -= d.radii*np.sin(q)
    rod = np.einsum("kij,nkj->nki", d.axis_frames, offset)/d.lengths[None,:,None]
    crank_z = d.axis_frames[:, :, 2]
    rocker_z = rot[:, None, :, 2]
    normal = crank_z + rocker_z
    normal -= rod*(normal*rod).sum(axis=2, keepdims=True)
    normal /= np.maximum(np.linalg.norm(normal, axis=2, keepdims=True), 1e-12)
    threshold = np.cos(np.radians(d.parameters["links"]["proxy_ball_swing_limit_deg"]))
    valid &= ((normal*crank_z).sum(2) >= threshold) & ((normal*rocker_z).sum(2) >= threshold)
    return np.degrees(q), valid.all(axis=1)
