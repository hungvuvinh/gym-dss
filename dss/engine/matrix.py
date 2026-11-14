"""Ma trận quyết định dùng chung cho mọi phương pháp. Không chạm database."""
from dataclasses import dataclass

BENEFIT = "benefit"  # thuộc tính lợi ích: cao thì tốt
COST = "cost"        # thuộc tính giá: thấp thì tốt
TARGET = "target"    # thuộc tính không đơn điệu: gần x0 nhất là tốt
DIRECTIONS = (BENEFIT, COST, TARGET)


@dataclass(frozen=True)
class Matrix:
    names: list[str]              # tên phương án, mỗi dòng một phương án
    codes: list[str]              # mã thuộc tính, mỗi cột một thuộc tính
    directions: list[str]         # BENEFIT | COST | TARGET cho từng cột
    targets: list[float | None]   # x0 của cột TARGET, None với cột khác
    values: list[list[float]]     # values[i][j] = giá trị phương án i theo thuộc tính j

    def __post_init__(self):
        n = len(self.codes)
        if len(self.directions) != n or len(self.targets) != n:
            raise ValueError("codes, directions, targets phải cùng độ dài")
        if len(self.values) != len(self.names):
            raise ValueError("số dòng phải bằng số phương án")
        for d, t in zip(self.directions, self.targets):
            if d not in DIRECTIONS:
                raise ValueError(f"hướng không hợp lệ: {d}")
            if d == TARGET and t is None:
                raise ValueError("thuộc tính không đơn điệu cần giá trị x0")
        for row in self.values:
            if len(row) != n:
                raise ValueError("mỗi dòng phải có đủ giá trị cho mọi thuộc tính")

    def subset(self, rows: list[int] | None = None, codes: list[str] | None = None) -> "Matrix":
        rows = list(range(len(self.names))) if rows is None else rows
        cols = list(range(len(self.codes))) if codes is None else [self.codes.index(c) for c in codes]
        return Matrix(
            names=[self.names[i] for i in rows],
            codes=[self.codes[j] for j in cols],
            directions=[self.directions[j] for j in cols],
            targets=[self.targets[j] for j in cols],
            values=[[self.values[i][j] for j in cols] for i in rows],
        )
