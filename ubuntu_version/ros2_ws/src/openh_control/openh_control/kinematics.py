"""V5 bench kinematics in cover coordinates [right, up, front].

forward and inverse use degrees, in left/right crank or X/Y tilt order.
Internal rotations use radians and geometry uses millimetres.
"""

import json
import math
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares


SIDES = ("L", "R")


def rx(angle):
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def ry(angle):
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rz(angle):
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])



def rocker_pose(alpha, beta):
    return rx(-alpha) @ ry(beta)


def cone_pose(tilt, azimuth):
    return np.array([
        math.atan2(math.sin(tilt) * math.sin(azimuth), math.cos(tilt)),
        math.asin(math.sin(tilt) * math.cos(azimuth)),
    ])


def angle_between(a, b):
    cosine = np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))
    return math.degrees(math.acos(float(np.clip(cosine, -1, 1))))


def rod_frame(a, b, preferred_normal):
    x = (b - a) / np.linalg.norm(b - a)
    z = preferred_normal - x * np.dot(preferred_normal, x)
    z /= np.linalg.norm(z)
    return np.column_stack([x, np.cross(z, x), z])


class Design:
    def __init__(self, parameters):
        self.parameters = parameters
        self.cover = parameters["cover"]
        self.mounts = [parameters["mounts"][side] for side in SIDES]
        self.pivot = np.array(parameters["pivot_mm"], dtype=float)
        self.axis_frames = np.array([rz(math.radians(m["yaw_deg"])) for m in self.mounts])
        self.radii = np.array([m["horn_hole_mm"] for m in self.mounts])
        self.ball_lift = parameters["servo"]["horn_ball_z_mm"] + parameters["links"]["ball_shim_mm"]
        self.sleeve_ball = np.array([parameters["sleeve"]["ball_centres_mm"][s] for s in SIDES], dtype=float)
        self.cover_front = self.cover["seat_z_mm"] + self.cover["thickness_mm"]
        self.servo_origins = np.array([
            [*m["axis_xy_mm"], self.cover_front + m["flange_thickness_mm"] + 8]
            for m in self.mounts
        ])
        self.servo_axes = self.servo_origins + np.array([
            frame @ np.array([0, m["slide_mm"], 0])
            for m, frame in zip(self.mounts, self.axis_frames)
        ])
        self.neutral_reference = np.deg2rad([m["horn_neutral_deg"] for m in self.mounts])
        self._validate()
        a, b = self.points(0, 0, self.neutral_reference)
        specified = parameters["links"]["ball_centres_length_mm"]
        self.lengths = np.array([
            length if specified[s] is None else specified[s]
            for s, length in zip(SIDES, np.linalg.norm(b - a, axis=1))
        ])
        shank = parameters["links"]["proxy_socket_offset_mm"]
        if any(self.lengths <= 2 * shank + 5):
            raise ValueError("Ball-centre length leaves insufficient space for both socket shanks and locknuts")
        self.neutral = self.inverse(0, 0, self.neutral_reference)
        a, b = self.points(0, 0, self.neutral)
        self.neutral_angle_deg = angle_between((a - b)[0, :2], (a - b)[1, :2])

    @classmethod
    def from_file(cls, path):
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def _validate(self):
        if self.parameters["servo"]["fixed_envelope_mm"] != [40.7, 19.7, 42.9]:
            raise ValueError("The MG996R envelope is fixed at 40.7 × 19.7 × 42.9 mm")
        if not all(r in (20, 24) for r in self.radii):
            raise ValueError("Select a 20 mm or 24 mm horn hole independently for each side")
        if self.cover["thickness_mm"] <= 0 or not 0 < self.cover["opening_diameter_mm"] < self.cover["outline_diameter_mm"]:
            raise ValueError("Invalid cover or opening size")
        for mount in self.mounts:
            travel = (mount["slot_length_mm"] - mount["slot_width_mm"]) / 2
            if mount["slot_width_mm"] < 3.2 or travel <= 0 or abs(mount["slide_mm"]) > travel:
                raise ValueError("The M3 seat fasteners must stay within the straight travel of the slots")
            if mount["flange_thickness_mm"] <= 0:
                raise ValueError("Mount flange thickness must be positive")
        if not self.sleeve_ball[0, 0] < 0 < self.sleeve_ball[1, 0]:
            raise ValueError("Sleeve balls must lie on opposite sides of the split")
        if self.parameters["links"]["ball_shim_mm"] <= 0:
            raise ValueError("Ball shim thickness must be positive")


    def points(self, alpha, beta, angles):
        radial = np.column_stack([
            self.radii * np.cos(angles), self.radii * np.sin(angles), np.full(2, self.ball_lift)
        ])
        a = self.servo_axes + np.einsum("ijk,ik->ij", self.axis_frames, radial)
        b = self.pivot + self.sleeve_ball @ rocker_pose(alpha, beta).T
        return a, b

    def inverse(self, alpha, beta, reference=None):
        if reference is None:
            reference = self.neutral
        _, b = self.points(alpha, beta, reference)
        angles = []
        for i, (frame, radius, length, previous) in enumerate(zip(self.axis_frames, self.radii, self.lengths, reference)):
            offset = frame.T @ (b[i] - self.servo_axes[i]) - [0, 0, self.ball_lift]
            planar = np.linalg.norm(offset[:2])
            if planar < 1e-8:
                raise ValueError(f"{SIDES[i]} linkage has no defined crank angle")
            cosine = (offset @ offset + radius**2 - length**2) / (2 * radius * planar)
            if abs(cosine) > 1 + 1e-10:
                raise ValueError(f"{SIDES[i]} linkage cannot reach rocker pose {np.rad2deg([alpha, beta])}")
            phase = math.atan2(offset[1], offset[0])
            separation = math.acos(float(np.clip(cosine, -1, 1)))
            delta = (np.array([phase + separation, phase - separation]) - previous + math.pi) % (2 * math.pi) - math.pi
            angles.append(previous + delta[np.argmin(abs(delta))])
        return np.array(angles)

    def metrics(self, alpha, beta, angles):
        a, b = self.points(alpha, beta, angles)
        rocker = rocker_pose(alpha, beta)
        rocker_y = rx(-alpha)[:, 1]
        leverage, articulation, rows = [], [], []
        for i, (frame, radius, q) in enumerate(zip(self.axis_frames, self.radii, angles)):
            d = b[i] - a[i]
            da = frame @ [-radius * math.sin(q), radius * math.cos(q), 0]
            v = b[i] - self.pivot
            db = np.column_stack([-np.cross([1, 0, 0], v), np.cross(rocker_y, v)])
            denominator = float(d @ da)
            if abs(denominator) < 1e-9:
                raise ValueError(f"{SIDES[i]} crank reaches a dead point")
            leverage.append(abs(denominator) / self.lengths[i])
            rows.append((d @ db) / denominator)
            normal = rod_frame(a[i], b[i], frame[:, 2] + rocker[:, 2])[:, 2]
            articulation.extend(angle_between(normal, axis) for axis in (frame[:, 2], rocker[:, 2]))
        factory = self.parameters["servo"]["factory_neutral_deg_assumed"] + np.rad2deg(angles - self.neutral)
        return {
            "closure_mm": float(np.max(abs(np.linalg.norm(b - a, axis=1) - self.lengths))),
            "crank_leverage_mm": float(min(leverage)),
            "ball_articulation_deg": float(max(articulation)),
            "condition_number": float(np.linalg.cond(rows)),
            "factory_angles_deg": factory.tolist(),
        }


def _geometry_path():
    source = Path(__file__).resolve().parents[1] / "config" / "mechanism.json"
    if source.is_file():
        return source
    from ament_index_python.packages import get_package_share_directory
    return Path(get_package_share_directory("openh_control")) / "config" / "mechanism.json"


drive = Design.from_file(_geometry_path())
LIMIT = drive.parameters["motion"]["prototype_cone_deg"]
NEUTRAL = np.degrees(drive.neutral)


def pose(xy):
    return cone_pose(math.radians(math.hypot(*xy)), math.atan2(xy[1], xy[0]))


def inverse(xy):
    if not math.hypot(*xy) <= LIMIT + 1e-9:
        raise ValueError("超出模型倾角范围")
    p = pose(xy)
    angles = drive.inverse(*p, reference=drive.neutral)
    m = drive.metrics(*p, angles)
    if (m["closure_mm"] > 1e-7 or m["crank_leverage_mm"] <= 1
            or m["ball_articulation_deg"] > drive.parameters["links"]["proxy_ball_swing_limit_deg"]
            or not math.isfinite(m["condition_number"])):
        raise ValueError("连杆几何约束不满足")
    return np.degrees(angles)


def forward(angles):
    if not np.isfinite(angles).all():
        raise ValueError("角度须为有限数")
    radians = np.radians(angles)

    def residual(xy):
        a, b = drive.points(*pose(xy), radians)
        return np.linalg.norm(a - b, axis=1) - drive.lengths

    fit = least_squares(residual, [0., 0.], bounds=(-LIMIT-1, LIMIT+1), gtol=1e-13)
    if not fit.success or max(abs(inverse(fit.x) - angles)) > 1e-5:
        raise ValueError("初始角不符合模型装配分支")
    return fit.x

