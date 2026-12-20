"""A class that provides the modal series solution scattering model."""

from math import log10

import numpy as np
from scipy.special import spherical_jn, spherical_yn

from .scattermodelbase import ScatterModelBase
from .utils import as_dict, h1, wavenumber
from .utils import boundary_type as bt


class MSSModel(ScatterModelBase):
    """Modal series solution (MSS) scattering model.

    This class calculates acoustic scatter from spheres and shells with various
    boundary conditions, as listed in the ``boundary_types`` class attribute.
    """

    def __init__(self) -> None:
        super().__init__()
        self.long_name = 'modal series solution'
        self.short_name = 'mss'
        self.analytical_type = 'exact'
        self.boundary_types = [bt.fixed_rigid, bt.pressure_release, bt.fluid_filled,
                               bt.fluid_shell_fluid_interior,
                               bt.fluid_shell_pressure_release_interior]
        self.shapes = ['sphere']
        self.max_ka = 20  # [1]

    def validate_parameters(self, params):
        """Validate the model parameters.

        See [here][echosms.scattermodelbase.ScatterModelBase.validate_parameters] for
        calling details.

        """
        p = as_dict(params)
        super()._present_and_in(p, ['boundary_type'], self.boundary_types)
        super()._present_and_positive(p, ['medium_rho', 'a', 'f'])

        types = np.unique(np.atleast_1d(p['boundary_type']))
        for t in types:
            mask = p['boundary_type'] == t
            match t:
                case bt.fluid_filled:
                    super()._present_and_positive(p, ['target_c', 'target_rho'], mask=mask)
                case bt.fluid_shell_fluid_interior:
                    super()._present_and_positive(p, ['target_c', 'target_rho', 'shell_c',
                                                      'shell_rho', 'shell_thickness'], mask=mask)
                case bt.fluid_shell_pressure_release_interior:
                    super()._present_and_positive(p, ['shell_c', 'shell_rho', 'shell_thickness'],
                                                  mask=mask)

    def calculate_ts_single(self, medium_c: float, medium_rho: float, a: float, f: float,
                            boundary_type: bt,
                            target_c: float | None = None, target_rho: float | None = None,
                            shell_c: float | None = None, shell_rho: float | None = None,
                            shell_thickness: float | None = None,
                            validate_parameters: bool = True,
                            **kwargs: dict) -> float:
        """Calculate the scatter using the mss model for one set of parameters.

        Parameters
        ----------
        medium_c :
            Sound speed in the fluid medium surrounding the target [m/s].
        medium_rho :
            Density of the fluid medium surrounding the target [kg/m³].
        a :
            Radius of the spherical target [m].
        f :
            Frequency to calculate the scattering at [Hz].
        boundary_type :
            The boundary type. Supported types are given in the `boundary_types` class variable.
        target_c :
            Sound speed in the fluid inside the sphere [m/s].
            Only required for `boundary_type` of ``fluid_filled``.
        target_rho :
            Density of the fluid inside the sphere [kg/m³].
            Only required for `boundary_type` of ``fluid_filled``.
        shell_c :
            Sound speed in the spherical shell [m/s].
            Only required for `boundary_type`s that include a fluid shell.
        shell_rho :
            Density in the spherical shell [kg/m³].
            Only required for `boundary_type`s that include a fluid shell.
        shell_thickness :
            Thickness of the spherical shell [m]. This value is subtracted from ``a`` to give
            the radius of the interior sphere.
            Only required for `boundary_type`s that include a fluid shell.
        validate_parameters :
            Whether to validate the model parameters.
        **kwargs :
            Additional names arguments are ignored.

        Returns
        -------
        :
            The target strength (re 1 m²) of the target [dB].

        Raises
        ------
        ValueError
            On unsupported input parameters.

        Notes
        -----
        The class implements the code in Section A.1 of Jech et al. (2015).

        References
        ----------
        Jech, J.M., Horne, J.K., Chu, D., Demer, D.A., Francis, D.T.I., Gorska, N.,
        Jones, B., Lavery, A.C., Stanton, T.K., Macaulay, G.J., Reeder, D.B., Sawada, K., 2015.
        Comparisons among ten models of acoustic backscattering used in aquatic ecosystem
        research. Journal of the Acoustical Society of America 138, 3742-3764.
        <https://doi.org/10.1121/1.4937607>

        """
        if validate_parameters:
            self.validate_parameters(locals())

        k0 = wavenumber(medium_c, f)
        ka = k0*a
        n = np.arange(0, round(ka+20))

        match boundary_type:
            case bt.fixed_rigid:
                A = [-spherical_jn(x, ka, derivative=True) / h1(x, ka, derivative=True) for x in n]
            case bt.pressure_release:
                A = [-spherical_jn(x, ka) / h1(x, ka) for x in n]
            case bt.fluid_filled:
                k1a = wavenumber(target_c, f)*a
                gh = target_rho/medium_rho * target_c/medium_c

                def Cn_fr(n) -> complex:
                    return\
                        ((spherical_jn(n, k1a, derivative=True)*spherical_yn(n, ka))
                            / (spherical_jn(n, k1a)*spherical_jn(n, ka, derivative=True))
                            - gh*(spherical_yn(n, ka, derivative=True)/
                                spherical_jn(n, ka, derivative=True)))\
                        / ((spherical_jn(n, k1a, derivative=True)*spherical_jn(n, ka))
                           / (spherical_jn(n, k1a)*spherical_jn(n, ka, derivative=True))-gh)

                A = -1/(1 + 1j*np.asarray(list(map(Cn_fr, n)), dtype=complex))
            case bt.fluid_shell_fluid_interior:
                b = a - shell_thickness

                g21 = shell_rho / medium_rho
                h21 = shell_c / medium_c
                g32 = target_rho / shell_rho
                h32 = target_c / shell_c

                k1a = wavenumber(medium_c, f) * a
                k2 = wavenumber(shell_c, f)
                k3b = wavenumber(target_c, f) * b

                def Cn_fsfi(n) -> complex:
                    (b1, b2, a11, a21, a12, a22, a32, a13, a23, a33) =\
                        MSSModel.__eqn9(n, k1a, g21, h21, k2*a, k2*b, k3b, h32, g32)
                    return (b1*a22*a33 + a13*b2*a32 - a12*b2*a33 - b1*a23*a32)\
                        / (a11*a22*a33 + a13*a21*a32 - a12*a21*a33 - a11*a23*a32)

                A = list(map(Cn_fsfi, n))
            case bt.fluid_shell_pressure_release_interior:
                b = a - shell_thickness

                g21 = shell_rho / medium_rho
                h21 = shell_c / medium_c

                k1a = wavenumber(medium_c, f) * a
                k2 = wavenumber(shell_c, f)
                ksa = k2 * a  # ksa is used in the paper, but isn't that the same as k2a?

                def Cn_fspri(n) -> complex:
                    (b1, b2, d1, d2, a11, a21) = MSSModel.__eqn10(n, k1a, g21, h21, ksa, k2*a, k2*b)
                    return (b1*d2-d1*b2) / (a11*d2-d1*a21)

                A = list(map(Cn_fspri, n))
            case _:
                raise ValueError(f'The {self.long_name} model does not support '
                                 f'a model type of "{boundary_type}".')

        fbs = -1j/k0 * np.sum((-1)**n * (2*n+1) * A)
        return 20*log10(abs(fbs))  # ts

    @staticmethod
    def __eqn9(n: int, k1a: float, g21: float, h21: float, k2a: float, k2b: float,
               k3b: float, h32: float, g32: float) -> float:
        """Variables in eqn 9 of Jech et al, 2015.

        Applies to a fluid interior shell.
        """  # ruff: ignore[missing-docstring-returns-section]
        (b1, b2, a11, a21) = MSSModel.__eqn9_10_common(n, k1a, g21, h21)
        # a31 = 0.0
        a12 = spherical_jn(n, k2a)
        a22 = spherical_jn(n, k2a, derivative=True)
        a32 = spherical_jn(n, k2b)*spherical_jn(n, k3b, derivative=True)\
            - g32*h32*spherical_jn(n, k2b, derivative=True)*spherical_jn(n, k3b)
        a13 = spherical_yn(n, k2a)
        a23 = spherical_yn(n, k2a, derivative=True)
        a33 = spherical_yn(n, k2b)*spherical_jn(n, k3b, derivative=True)\
            - g32*h32*spherical_yn(n, k2b, derivative=True)*spherical_jn(n, k3b)

        return b1, b2, a11, a21, a12, a22, a32, a13, a23, a33

    @staticmethod
    def __eqn10(n: int, k1a: float, g21: float, h21: float, ksa: float,
                k2a: float, k2b: float) -> float:
        """Variables in eqn 10 of Jech et al, 2015.

        Applies to a pressure release interior shell.
        """  # ruff: ignore[missing-docstring-returns-section]
        (b1, b2, a11, a21) = MSSModel.__eqn9_10_common(n, k1a, g21, h21)
        d1 = spherical_jn(n, ksa)*spherical_yn(n, k2b) - spherical_jn(n, k2b)*spherical_yn(n, k2a)
        d2 = spherical_jn(n, ksa, derivative=True)*spherical_yn(n, k2b)\
            - spherical_jn(n, k2b)*spherical_yn(n, k2a, derivative=True)

        return b1, b2, d1, d2, a11, a21

    @staticmethod
    def __eqn9_10_common(n: int, k1a: float, g21: float, h21: float) -> float:
        """Variables common to eqn 9 and 10 of Jech et al, 2015."""  # ruff: ignore[missing-docstring-returns-section]
        b1 = spherical_jn(n, k1a)
        b2 = g21*h21 * spherical_jn(n, k1a, derivative=True)
        a11 = -h1(n, k1a)
        a21 = -g21*h21 * h1(n, k1a, derivative=True)

        return b1, b2, a11, a21
