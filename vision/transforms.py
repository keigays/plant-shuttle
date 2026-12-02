"""Pure coordinate transformations. No tool-offset or motion authorization."""
from .models import RigidTransform, exact, vector


def apply(transform, point_mm):
    exact(transform,RigidTransform)
    p=vector(point_mm,3)
    m=transform.matrix
    return vector(tuple(sum(m[i][j]*p[j] for j in range(3))+m[i][3]
                        for i in range(3)),3)


def inverse(transform):
    exact(transform,RigidTransform)
    m=transform.matrix
    r=tuple(tuple(m[j][i] for j in range(3)) for i in range(3))
    t=tuple(-sum(r[i][j]*m[j][3] for j in range(3)) for i in range(3))
    return RigidTransform(transform.to_frame,transform.from_frame,
                          tuple(r[i]+(t[i],) for i in range(3))+((0,0,0,1),),
                          transform.revision,"inverse:"+transform.source)


def compose(outer, inner):
    """outer @ inner, matching frames and calibration revision."""
    exact(outer,RigidTransform)
    exact(inner,RigidTransform)
    if outer.from_frame!=inner.to_frame or outer.revision!=inner.revision:
        raise ValueError("incompatible transform chain")
    a,b=outer.matrix,inner.matrix
    m=tuple(tuple(sum(a[i][k]*b[k][j] for k in range(4)) for j in range(4))
            for i in range(4))
    return RigidTransform(inner.from_frame,outer.to_frame,m,outer.revision,
                          outer.source+" @ "+inner.source)


def camera_to_arm(arm_from_board,camera_from_board):
    if ((arm_from_board.from_frame,arm_from_board.to_frame)!=("M","B") or
            (camera_from_board.from_frame,camera_from_board.to_frame)!=("M","C")):
        raise ValueError("expected T_B_M and T_C_M")
    return compose(arm_from_board,inverse(camera_from_board))


def platform_point_to_arm(point_p_mm, camera_to_arm_transform, final_platform_pose):
    """Numeric candidate only; caller must validate latest evidence separately."""
    from .models import PlatformPose
    exact(final_platform_pose,PlatformPose)
    exact(camera_to_arm_transform,RigidTransform)
    if (camera_to_arm_transform.from_frame,camera_to_arm_transform.to_frame)!=("C","B"):
        raise ValueError("expected T_B_C")
    return apply(compose(camera_to_arm_transform,final_platform_pose.transform),point_p_mm)
