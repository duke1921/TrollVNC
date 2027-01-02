#import "TRTask.h"

#import <errno.h>
#import <fcntl.h>
#import <limits.h>
#import <signal.h>
#import <stdlib.h>
#import <string.h>
#import <sys/stat.h>
#import <sys/types.h>
#import <sys/wait.h>
#import <unistd.h>

#define POSIX_SPAWN_PERSONA_FLAGS_OVERRIDE 1
extern int posix_spawnattr_set_persona_np(const posix_spawnattr_t * __restrict, uid_t, uint32_t);
extern int posix_spawnattr_set_persona_uid_np(const posix_spawnattr_t * __restrict, uid_t);
extern int posix_spawnattr_set_persona_gid_np(const posix_spawnattr_t * __restrict, gid_t);

@interface TRTask () {
    pid_t _processIdentifier;
    BOOL _running;
    int32_t _terminationStatus;
    TRTaskTerminationReason _terminationReason;
    BOOL _hasStarted;
    BOOL _hasFinished;
    dispatch_queue_t _monitorQueue;
}
@end

@implementation TRTask

static NSError *TRPosixError(int code, NSString *path)
{
    NSMutableDictionary *userInfo = [NSMutableDictionary dictionary];
    if (path) {
        userInfo[NSURLErrorKey] = [NSURL fileURLWithPath:path];
        userInfo[NSLocalizedDescriptionKey] = [NSString stringWithFormat:@"%@: %s", path, strerror(code)];
    }
    return [NSError errorWithDomain:NSPOSIXErrorDomain code:code userInfo:userInfo];
}

static int TRAddStandardStream(posix_spawn_file_actions_t *actions, id stream, int targetFD, int *nullFD)
{
    int sourceFD = -1;
    BOOL sourceIsNull = NO;
    if (!stream || stream == [NSFileHandle nullDevice]) {
        if (*nullFD < 0) {
            *nullFD = open("/dev/null", O_RDWR);
            if (*nullFD < 0) {
                return errno;
            }
        }
        sourceFD = *nullFD;
        sourceIsNull = YES;
    } else if ([stream isKindOfClass:[NSPipe class]]) {
        NSPipe *pipe = (NSPipe *)stream;
        sourceFD = targetFD == STDIN_FILENO ? pipe.fileHandleForReading.fileDescriptor : pipe.fileHandleForWriting.fileDescriptor;
    } else if ([stream isKindOfClass:[NSFileHandle class]]) {
        sourceFD = ((NSFileHandle *)stream).fileDescriptor;
    }

    if (sourceFD < 0 || sourceFD == targetFD) {
        return sourceFD < 0 ? EBADF : 0;
    }
    int rc = posix_spawn_file_actions_adddup2(actions, sourceFD, targetFD);
    if (rc == 0 && sourceIsNull) {
        rc = posix_spawn_file_actions_addclose(actions, sourceFD);
    }
    return rc;
}

- (instancetype)init
{
    self = [super init];
    if (self) {
        char path[PATH_MAX];
        if (getcwd(path, sizeof(path))) {
            _currentDirectoryURL = [NSURL fileURLWithPath:[NSString stringWithUTF8String:path] isDirectory:YES];
        }
        _userIdentifier = getuid();
        _groupIdentifier = getgid();
        _processGroupIdentifier = 0;
        _terminationReason = TRTaskTerminationReasonExit;
        _terminationStatus = 0;
        _monitorQueue = dispatch_queue_create("com.82flex.trollvnc.TRTask.monitor", DISPATCH_QUEUE_SERIAL);
    }
    return self;
}

- (pid_t)processIdentifier
{
    @synchronized (self) {
        return _processIdentifier;
    }
}

- (BOOL)isRunning
{
    @synchronized (self) {
        return _running;
    }
}

- (int32_t)terminationStatus
{
    @synchronized (self) {
        return _terminationStatus;
    }
}

- (TRTaskTerminationReason)terminationReason
{
    @synchronized (self) {
        return _terminationReason;
    }
}

- (BOOL)launchAndReturnError:(NSError **)error
{
    @synchronized (self) {
        if (_hasStarted || _hasFinished) {
            if (error) {
                *error = [NSError errorWithDomain:NSCocoaErrorDomain code:NSExecutableLoadError userInfo:@{
                    NSLocalizedDescriptionKey: @"The process is launched more than once.",
                }];
            }
            return NO;
        }
        _hasStarted = YES;
    }

    NSString *launchPath = self.executableURL.path;
    NSArray<NSString *> *configuredArguments = [self.arguments copy] ?: @[];
    NSDictionary<NSString *, NSString *> *configuredEnvironment = [self.environment copy]
        ?: [NSProcessInfo processInfo].environment;
    NSString *workingDirectory = self.currentDirectoryURL.path;
    id input = self.standardInput;
    id output = self.standardOutput;
    id standardError = self.standardError;

    char **argv = NULL;
    char **envp = NULL;
    NSUInteger argvCount = 0;
    NSUInteger envCount = 0;
    int nullFD = -1;
    int rc = 0;
    pid_t childPID = -1;
    char *previousDirectory = NULL;
    BOOL actionsInitialized = NO;
    BOOL attributesInitialized = NO;
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attributes;

    if (!launchPath || !self.executableURL.isFileURL) {
        rc = ENOENT;
        goto cleanup;
    }

    struct stat executableStat;
    if (stat(launchPath.fileSystemRepresentation, &executableStat) != 0) {
        rc = errno;
        goto cleanup;
    }
    if ((executableStat.st_mode & S_IFMT) != S_IFREG) {
        rc = ENOENT;
        goto cleanup;
    }
    if (access(launchPath.fileSystemRepresentation, X_OK) != 0) {
        rc = errno;
        goto cleanup;
    }

    argvCount = configuredArguments.count + 1;
    argv = (char **)calloc(argvCount + 1, sizeof(char *));
    if (!argv) {
        rc = ENOMEM;
        goto cleanup;
    }
    argv[0] = strdup(launchPath.fileSystemRepresentation);
    for (NSUInteger index = 0; index < configuredArguments.count; index++) {
        argv[index + 1] = strdup(configuredArguments[index].UTF8String);
    }

    envp = (char **)calloc(configuredEnvironment.count + 1, sizeof(char *));
    if (!envp) {
        rc = ENOMEM;
        goto cleanup;
    }
    for (NSString *key in configuredEnvironment) {
        NSString *value = configuredEnvironment[key];
        NSString *pair = [NSString stringWithFormat:@"%@=%@", key, value];
        envp[envCount++] = strdup(pair.UTF8String);
    }

    rc = posix_spawn_file_actions_init(&actions);
    if (rc != 0) {
        goto cleanup;
    }
    actionsInitialized = YES;

    rc = TRAddStandardStream(&actions, input, STDIN_FILENO, &nullFD);
    if (rc != 0) goto cleanup;
    rc = TRAddStandardStream(&actions, output, STDOUT_FILENO, &nullFD);
    if (rc != 0) goto cleanup;
    rc = TRAddStandardStream(&actions, standardError, STDERR_FILENO, &nullFD);
    if (rc != 0) goto cleanup;

    rc = posix_spawnattr_init(&attributes);
    if (rc != 0) goto cleanup;
    attributesInitialized = YES;

    sigset_t noSignals;
    sigemptyset(&noSignals);
    rc = posix_spawnattr_setsigmask(&attributes, &noSignals);
    if (rc != 0) goto cleanup;

    sigset_t defaultSignals;
    sigfillset(&defaultSignals);
    sigdelset(&defaultSignals, SIGKILL);
    sigdelset(&defaultSignals, SIGSTOP);
    rc = posix_spawnattr_setsigdefault(&attributes, &defaultSignals);
    if (rc != 0) goto cleanup;

    rc = posix_spawnattr_setpgroup(&attributes, self.processGroupIdentifier);
    if (rc != 0) goto cleanup;
    rc = posix_spawnattr_setflags(&attributes, POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSIGDEF | POSIX_SPAWN_SETPGROUP);
    if (rc != 0) goto cleanup;

    uid_t currentUID = getuid();
    gid_t currentGID = getgid();
    if (self.userIdentifier != currentUID || self.groupIdentifier != currentGID) {
        rc = posix_spawnattr_set_persona_np(&attributes, 99, POSIX_SPAWN_PERSONA_FLAGS_OVERRIDE);
        if (rc != 0) goto cleanup;
        if (self.userIdentifier != currentUID) {
            rc = posix_spawnattr_set_persona_uid_np(&attributes, self.userIdentifier);
            if (rc != 0) goto cleanup;
        }
        if (self.groupIdentifier != currentGID) {
            rc = posix_spawnattr_set_persona_gid_np(&attributes, self.groupIdentifier);
            if (rc != 0) goto cleanup;
        }
    }

    if (workingDirectory.length) {
        previousDirectory = getcwd(NULL, 0);
        if (!previousDirectory || chdir(workingDirectory.fileSystemRepresentation) != 0) {
            rc = errno ? errno : ENOENT;
            goto cleanup;
        }
    }

    rc = posix_spawn(&childPID, launchPath.fileSystemRepresentation, &actions, &attributes, argv, envp);
    if (previousDirectory && chdir(previousDirectory) != 0) {
        // Never turn a successful spawn into an unmonitored child merely because
        // restoring the parent's directory failed. The manager uses one serial
        // launch queue, so this path is already constrained to launch teardown.
        NSLog(@"TRTask failed to restore working directory: %s", strerror(errno));
    }

cleanup:
    if (previousDirectory) {
        free(previousDirectory);
        previousDirectory = NULL;
    }
    if (attributesInitialized) {
        posix_spawnattr_destroy(&attributes);
    }
    if (actionsInitialized) {
        posix_spawn_file_actions_destroy(&actions);
    }
    if (nullFD >= 0) {
        close(nullFD);
    }
    if (argv) {
        for (NSUInteger index = 0; index < argvCount; index++) {
            free(argv[index]);
        }
        free(argv);
    }
    if (envp) {
        for (NSUInteger index = 0; index < envCount; index++) {
            free(envp[index]);
        }
        free(envp);
    }

    if (rc != 0 || childPID <= 0) {
        if (error) {
            *error = TRPosixError(rc ? rc : ENOENT, launchPath);
        }
        @synchronized (self) {
            _hasFinished = YES;
            _running = NO;
        }
        return NO;
    }

    @synchronized (self) {
        _processIdentifier = childPID;
        _running = YES;
        _hasFinished = NO;
        _terminationStatus = 0;
        _terminationReason = TRTaskTerminationReasonExit;
    }

    dispatch_async(_monitorQueue, ^{
        int waitStatus = 0;
        pid_t waitResult;
        do {
            waitResult = waitpid(childPID, &waitStatus, 0);
        } while (waitResult < 0 && errno == EINTR);

        int32_t status = waitResult < 0 ? -1 : (WIFEXITED(waitStatus) ? WEXITSTATUS(waitStatus) : WTERMSIG(waitStatus));
        TRTaskTerminationReason reason = waitResult >= 0 && WIFSIGNALED(waitStatus)
            ? TRTaskTerminationReasonUncaughtSignal : TRTaskTerminationReasonExit;
        @synchronized (self) {
            _terminationStatus = status;
            _terminationReason = reason;
            _running = NO;
            _hasFinished = YES;
        }
        void (^handler)(TRTask *) = self.terminationHandler;
        if (handler) {
            handler(self);
        }
    });
    return YES;
}

- (void)interrupt
{
    if (self.isRunning) {
        kill(self.processIdentifier, SIGINT);
    }
}

- (void)terminate
{
    if (self.isRunning) {
        kill(self.processIdentifier, SIGTERM);
    }
}

- (BOOL)suspend
{
    return self.isRunning && kill(self.processIdentifier, SIGSTOP) == 0;
}

- (BOOL)resume
{
    return self.processIdentifier > 0 && kill(self.processIdentifier, SIGCONT) == 0;
}

@end
