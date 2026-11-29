// Round 4, phase C: the three screens a visitor can meet before the tool opens.
// The access code is not a sign-in, picking a role is, and a signed-in person
// with no role is told who to ask rather than shown an empty tool.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import type { AccessState } from "../auth";
import { AccessGate, NoRole, RolePicker } from "./Login";

const enterCode = vi.fn();
const pickRole = vi.fn();

vi.mock("../auth", async (real) => ({
  ...(await real<typeof import("../auth")>()),
  enterCode: (code: string) => enterCode(code),
  pickRole: (role: string) => pickRole(role),
}));

const demo: AccessState = {
  mode: "demo",
  code_required: true,
  notice: null,
  demo: {
    switching: true,
    roles: [
      { role: "Faculty", name: "Demo Teacher", label: "Teacher", description: "The full tool." },
      { role: "ProgramCoordinator", name: "Demo Coordinator", label: "Program coordinator", description: "Read only." },
      { role: "ProjectTeam", name: "Demo Project Team", label: "Project team", description: "Plus metrics." },
    ],
  },
};

afterEach(() => {
  cleanup();
  enterCode.mockReset();
  pickRole.mockReset();
});

describe("the access code", () => {
  it("says what the server said when the code is wrong, and does not continue", async () => {
    enterCode.mockRejectedValue(new ApiError(403, "That code is not right."));
    const onEntered = vi.fn();
    render(<AccessGate onEntered={onEntered} />);

    fireEvent.change(screen.getByLabelText("Access code"), { target: { value: "nope" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect((await screen.findByRole("alert")).textContent).toContain("That code is not right.");
    expect(onEntered).not.toHaveBeenCalled();
  });

  it("continues once the code is accepted", async () => {
    enterCode.mockResolvedValue(undefined);
    const onEntered = vi.fn();
    render(<AccessGate onEntered={onEntered} />);

    fireEvent.change(screen.getByLabelText("Access code"), { target: { value: "right-code" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => expect(onEntered).toHaveBeenCalled());
    expect(enterCode).toHaveBeenCalledWith("right-code");
  });

  it("will not submit an empty code", () => {
    render(<AccessGate onEntered={vi.fn()} />);
    expect((screen.getByRole("button", { name: "Continue" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("the demo role picker", () => {
  it("offers every role the server sent, and sends back the role value", async () => {
    pickRole.mockResolvedValue(undefined);
    const onPicked = vi.fn();
    render(<RolePicker state={demo} onPicked={onPicked} />);

    expect(screen.getByRole("button", { name: /Teacher/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Program coordinator/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Project team/ })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Project team/ }));
    // The value, not the label: the label is what IT calls the role in words.
    await waitFor(() => expect(pickRole).toHaveBeenCalledWith("ProjectTeam"));
    await waitFor(() => expect(onPicked).toHaveBeenCalled());
  });

  it("shows the refusal when the server will not change role", async () => {
    pickRole.mockRejectedValue(new ApiError(403, "Changing role is switched off on this instance."));
    render(<RolePicker state={demo} onPicked={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /Teacher/ }));
    expect((await screen.findByRole("alert")).textContent).toContain("Changing role is switched off");
  });
});

describe("signed in with no role", () => {
  it("names the person and says who to ask", () => {
    render(<NoRole name="Sara Nasser" onSignOut={vi.fn()} />);
    expect(screen.getByRole("heading", { name: /do not have access/i })).toBeTruthy();
    expect(screen.getByText(/Ask IT to assign you one/)).toBeTruthy();
    expect(screen.getByText(/Sara Nasser/)).toBeTruthy();
  });
});
